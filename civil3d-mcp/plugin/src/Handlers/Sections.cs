// Líneas de muestreo, vistas de sección y movimiento de tierras por áreas extremas medias.
using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using static Civil3DMcp.U;
using Surface = Autodesk.Civil.DatabaseServices.Surface;

namespace Civil3DMcp.Handlers
{
    public static class Sections
    {
        static List<double> Stations(Alignment al, Args a)
        {
            double st0 = a.Num("start_station", al.StartingStation), st1 = a.Num("end_station", al.EndingStation);
            double step = a.Num("interval", 20);
            if (step <= 0) throw new McpException("'interval' debe ser > 0.");
            var res = new List<double>();
            for (double s = Math.Ceiling(st0 / step - 1e-9) * step; s <= st1 + 1e-6; s += step) res.Add(Math.Round(s, 6));
            if (res.Count == 0 || Math.Abs(res[0] - st0) > 1e-6) res.Insert(0, st0);
            if (Math.Abs(res[res.Count - 1] - st1) > 1e-6) res.Add(st1);
            return res;
        }

        [Cmd("create_sample_lines")]
        public static object SampleLines(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var al = c.Get<Alignment>(aid);
            var gname = a.Str("group_name", "SL - " + al.Name);
            var existing = Ids(al.GetSampleLineGroupIds()).Select(i => NameOf(c, i));
            gname = UniqueName(existing, gname);
            var gid = SampleLineGroup.Create(gname, aid);
            double left = a.Num("left_width", 30), right = a.Num("right_width", 30);
            int n = 0;
            foreach (var st in Stations(al, a))
            {
                double xl = 0, yl = 0, xr = 0, yr = 0;
                al.PointLocation(st, -left, ref xl, ref yl);
                al.PointLocation(st, right, ref xr, ref yr);
                var pts = new Point2dCollection { new Point2d(xl, yl), new Point2d(xr, yr) };
                SampleLine.Create(al.GetStationStringWithEquations(st), gid, pts);
                n++;
            }
            var grp = c.Get<SampleLineGroup>(gid, true);
            var sampled = new List<string>();
            foreach (SectionSource src in grp.GetSectionSources())
            {
                src.IsSampled = true;
                sampled.Add($"{NameOf(c, src.SourceId) ?? src.SourceName} ({src.SourceType})");
            }
            return D("group", gname, "handle", H(gid), "sample_lines", n, "sampled_sources", sampled);
        }

        [Cmd("create_section_views")]
        public static object Views(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var al = c.Get<Alignment>(aid);
            var gid = Find(c, a.ReqStr("group"), Ids(al.GetSampleLineGroupIds()), "el grupo de líneas de muestreo");
            var grp = c.Get<SampleLineGroup>(gid);
            double x0 = a.ReqNum("x"), y0 = a.ReqNum("y");
            int cols = a.Int("columns", 5);
            double dx = a.Num("spacing_x", 120), dy = a.Num("spacing_y", 60);
            var made = new List<string>();
            int i = 0;
            foreach (var sl in Ids(grp.GetSampleLineIds()).OrderBy(s => c.Get<SampleLine>(s).Station))
            {
                int col = i % cols, row = i / cols;
                var at = new Point3d(x0 + col * dx, y0 - row * dy, 0);
                var id = SectionView.Create("SV " + c.Get<SampleLine>(sl).Name, sl, at);
                if (a.Has("style"))
                    c.Get<SectionView>(id, true).StyleId = Style(c, c.Civ.Styles.SectionViewStyles, a.Str("style"), "vista de sección");
                made.Add(H(id));
                i++;
            }
            return D("section_views", made.Count, "handles", made);
        }

        /// <summary>
        /// Áreas de corte y relleno de una sección: d = cota diseño − cota terreno (>0 relleno) muestreada
        /// a lo ancho; integración trapecial repartiendo los tramos donde d cambia de signo; null = sin dato.
        /// </summary>
        public static (double cut, double fill) SectionAreas(IList<(double off, double? d)> samples)
        {
            double cut = 0, fill = 0;
            for (int i = 1; i < samples.Count; i++)
            {
                var (o0, d0n) = samples[i - 1];
                var (o1, d1n) = samples[i];
                if (!d0n.HasValue || !d1n.HasValue) continue;
                double d0 = d0n.Value, d1 = d1n.Value, w = o1 - o0;
                if (d0 * d1 >= 0)
                {
                    double area = (d0 + d1) / 2 * w;
                    if (area > 0) fill += area; else cut -= area;
                }
                else
                {
                    double t = Math.Abs(d0) / (Math.Abs(d0) + Math.Abs(d1));
                    double a0 = d0 / 2 * w * t, a1 = d1 / 2 * w * (1 - t);
                    if (a0 > 0) fill += a0; else cut -= a0;
                    if (a1 > 0) fill += a1; else cut -= a1;
                }
            }
            return (cut, fill);
        }

        /// <summary>
        /// Movimiento de tierras entre dos superficies por áreas extremas medias, muestreando cada sección
        /// transversal directamente sobre las superficies (no requiere tablas de materiales de Civil 3D).
        /// </summary>
        [Cmd("earthwork_by_sections")]
        public static object Earthwork(Ctx c, Args a)
        {
            var al = c.Get<Alignment>(AlignmentId(c, a.ReqStr("alignment")));
            var eg = c.Get<Surface>(SurfaceId(c, a.ReqStr("existing_surface")));
            var fg = c.Get<Surface>(SurfaceId(c, a.ReqStr("design_surface")));
            double left = a.Num("left_width", 30), right = a.Num("right_width", 30), dxs = a.Num("sample_step", 0.5);
            double swell = a.Num("cut_factor", 1.0), shrink = a.Num("fill_factor", 1.0);
            var rows = new List<object>();
            double prevSt = double.NaN, prevCut = 0, prevFill = 0, cumCut = 0, cumFill = 0;
            foreach (var st in Stations(al, a))
            {
                var samples = new List<(double off, double? d)>();
                for (double off = -left; off <= right + 1e-9; off += dxs)
                {
                    double x = 0, y = 0;
                    al.PointLocation(st, off, ref x, ref y);
                    try { samples.Add((off, fg.FindElevationAtXY(x, y) - eg.FindElevationAtXY(x, y))); }  // >0 relleno
                    catch { samples.Add((off, null)); }                                                   // fuera de una superficie
                }
                var (cut, fill) = SectionAreas(samples);
                double vCut = 0, vFill = 0;
                if (!double.IsNaN(prevSt))
                {
                    double L = st - prevSt;
                    vCut = (prevCut + cut) / 2 * L * swell;
                    vFill = (prevFill + fill) / 2 * L * shrink;
                    cumCut += vCut; cumFill += vFill;
                }
                rows.Add(D("station", R(st, 3), "station_text", al.GetStationStringWithEquations(st),
                           "cut_area", R(cut, 3), "fill_area", R(fill, 3), "cut_volume", R(vCut, 2), "fill_volume", R(vFill, 2),
                           "cumulative_cut", R(cumCut, 2), "cumulative_fill", R(cumFill, 2),
                           "mass_ordinate", R(cumCut - cumFill, 2)));
                prevSt = st; prevCut = cut; prevFill = fill;
            }
            return D("alignment", al.Name, "method", "áreas extremas medias", "existing", eg.Name, "design", fg.Name,
                     "total_cut", R(cumCut, 2), "total_fill", R(cumFill, 2), "net", R(cumCut - cumFill, 2),
                     "cut_factor", swell, "fill_factor", shrink, "sections", rows);
        }
    }
}
