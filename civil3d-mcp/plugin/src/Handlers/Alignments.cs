// Ejes (alineamientos) y perfiles.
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
    public static class Alignments
    {
        static Dictionary<string, object> Info(Ctx c, ObjectId id, bool detail = false)
        {
            var al = c.Get<Alignment>(id);
            var d = D("name", al.Name, "handle", H(id), "length", R(al.Length, 3),
                      "start_station", R(al.StartingStation, 3), "end_station", R(al.EndingStation, 3),
                      "style", al.StyleName, "site", al.IsSiteless ? null : al.SiteName,
                      "profiles", Profiles(c, id).Select(p => c.Get<Profile>(p).Name).ToList());
            if (!detail) return d;
            var ents = new List<object>();
            foreach (AlignmentEntity e in al.Entities)
            {
                var ed = D("id", e.EntityId, "type", e.EntityType.ToString());
                switch (e)
                {
                    case AlignmentLine ln:
                        ed["start_station"] = R(ln.StartStation, 3); ed["end_station"] = R(ln.EndStation, 3);
                        ed["length"] = R(ln.Length, 3); ed["start"] = P(ln.StartPoint); ed["end"] = P(ln.EndPoint);
                        break;
                    case AlignmentArc arc:
                        ed["start_station"] = R(arc.StartStation, 3); ed["end_station"] = R(arc.EndStation, 3);
                        ed["length"] = R(arc.Length, 3); ed["radius"] = R(arc.Radius, 3); ed["clockwise"] = arc.Clockwise;
                        break;
                }
                ents.Add(ed);
            }
            d["entities"] = ents;
            return d;
        }

        [Cmd("list_alignments")]
        public static object List(Ctx c, Args a) => Alignments(c).Select(i => (object)Info(c, i)).ToList();

        [Cmd("get_alignment_info")]
        public static object Get(Ctx c, Args a) => Info(c, AlignmentId(c, a.ReqStr("alignment")), true);

        static void CheckName(Ctx c, string name)
        {
            if (Alignments(c).Any(i => string.Equals(c.Get<Alignment>(i).Name, name, StringComparison.OrdinalIgnoreCase)))
                throw new McpException($"Ya existe un eje llamado '{name}'.");
        }

        [Cmd("create_alignment_from_polyline")]
        public static object FromPolyline(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            CheckName(c, name);
            var opts = new PolylineOptions
            {
                PlineId = ReqHandle(c, a.ReqStr("polyline")),
                AddCurvesBetweenTangents = a.Bool("add_curves", true),
                EraseExistingEntities = a.Bool("erase_polyline", false)
            };
            var id = Alignment.Create(c.Civ, opts, name, SiteId(c, a.Str("site")), Layer(c, a.Str("layer", "C-ROAD-ALIGN")),
                Style(c, c.Civ.Styles.AlignmentStyles, a.Str("style"), "eje"),
                Style(c, c.Civ.Styles.LabelSetStyles.AlignmentLabelSetStyles, a.Str("label_set"), "conjunto de etiquetas de eje"));
            return Info(c, id, true);
        }

        [Cmd("create_alignment_from_pis")]
        public static object FromPis(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            CheckName(c, name);
            var pis = a.Points("pis");
            if (pis.Count < 2) throw new McpException("Se necesitan al menos 2 PI.");
            var radii = a.Nums("radii");
            double defR = a.Num("radius", 100);
            var id = Alignment.Create(c.Civ, name, SiteId(c, a.Str("site")), Layer(c, a.Str("layer", "C-ROAD-ALIGN")),
                Style(c, c.Civ.Styles.AlignmentStyles, a.Str("style"), "eje"),
                Style(c, c.Civ.Styles.LabelSetStyles.AlignmentLabelSetStyles, a.Str("label_set"), "conjunto de etiquetas de eje"));
            var al = c.Get<Alignment>(id, true);
            var lines = new List<AlignmentLine>();
            for (int i = 0; i + 1 < pis.Count; i++)
                lines.Add(al.Entities.AddFixedLine(new Point3d(pis[i].X, pis[i].Y, 0), new Point3d(pis[i + 1].X, pis[i + 1].Y, 0)));
            for (int i = 0; i + 1 < lines.Count; i++)
            {
                double r = i < radii.Count ? radii[i] : defR;
                if (r <= 0) continue;
                al.Entities.AddFreeCurve(lines[i].EntityId, lines[i + 1].EntityId, r, CurveParamType.Radius, false, CurveType.Compound);
            }
            return Info(c, id, true);
        }

        [Cmd("create_offset_alignment")]
        public static object Offset(Ctx c, Args a)
        {
            var pid = AlignmentId(c, a.ReqStr("alignment"));
            double off = a.ReqNum("offset");
            var parent = c.Get<Alignment>(pid);
            var name = a.Str("name", $"{parent.Name} {(off < 0 ? "Izq" : "Der")} {Math.Abs(off):0.##}");
            var id = Alignment.CreateOffsetAlignment(name, pid, off, Style(c, c.Civ.Styles.AlignmentStyles, a.Str("style"), "eje"));
            return Info(c, id);
        }

        [Cmd("station_offset")]
        public static object StaOff(Ctx c, Args a)
        {
            var al = c.Get<Alignment>(AlignmentId(c, a.ReqStr("alignment")));
            var res = new List<object>();
            foreach (var p in a.Points("points"))
            {
                double st = 0, off = 0; bool outside = false;
                al.StationOffsetAcceptOutOfRange(p.X, p.Y, ref st, ref off, ref outside);
                res.Add(D("x", R(p.X), "y", R(p.Y), "station", R(st, 3), "station_text", al.GetStationStringWithEquations(st),
                          "offset", R(off, 3), "side", off < 0 ? "izquierda" : "derecha", "out_of_range", outside));
            }
            return res;
        }

        [Cmd("point_at_station")]
        public static object PointAt(Ctx c, Args a)
        {
            var al = c.Get<Alignment>(AlignmentId(c, a.ReqStr("alignment")));
            double off = a.Num("offset", 0);
            var res = new List<object>();
            foreach (var st in a.Nums("stations"))
            {
                double x = 0, y = 0, brg = 0;
                al.PointLocation(st, off, 0.001, ref x, ref y, ref brg);
                res.Add(D("station", st, "offset", off, "x", R(x), "y", R(y), "bearing_rad", R(brg, 6)));
            }
            return res;
        }

        // ------------------------------------------------------------------- perfiles
        static Dictionary<string, object> ProfInfo(Ctx c, ObjectId id)
        {
            var p = c.Get<Profile>(id);
            var d = D("name", p.Name, "handle", H(id), "type", p.ProfileType.ToString(), "style", p.StyleName,
                      "start_station", R(p.StartingStation, 3), "end_station", R(p.EndingStation, 3),
                      "z_min", R(p.ElevationMin, 3), "z_max", R(p.ElevationMax, 3));
            try
            {
                var pvis = new List<object>();
                foreach (ProfilePVI v in p.PVIs)
                    pvis.Add(D("station", R(v.Station, 3), "elevation", R(v.Elevation, 3),
                               "grade_in_pct", R(v.GradeIn * 100, 3), "grade_out_pct", R(v.GradeOut * 100, 3), "type", v.PVIType.ToString()));
                if (pvis.Count <= 200) d["pvis"] = pvis; else d["pvi_count"] = pvis.Count;
            }
            catch { }
            return d;
        }

        [Cmd("list_profiles")]
        public static object Profiles_(Ctx c, Args a) =>
            Profiles(c, AlignmentId(c, a.ReqStr("alignment"))).Select(i => (object)ProfInfo(c, i)).ToList();

        [Cmd("create_surface_profile")]
        public static object FromSurface(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var sid = SurfaceId(c, a.ReqStr("surface"));
            var name = a.Str("name", $"{c.Get<Alignment>(aid).Name} - {c.Get<Surface>(sid).Name}");
            var layer = Layer(c, a.Str("layer", "C-ROAD-PROF"));
            var style = Style(c, c.Civ.Styles.ProfileStyles, a.Str("style"), "perfil");
            var ls = Style(c, c.Civ.Styles.LabelSetStyles.ProfileLabelSetStyles, a.Str("label_set"), "etiquetas de perfil");
            var id = a.Has("offset")
                ? Profile.CreateFromSurface(name, aid, sid, layer, style, ls, a.Num("offset", 0),
                    c.Get<Alignment>(aid).StartingStation, c.Get<Alignment>(aid).EndingStation)
                : Profile.CreateFromSurface(name, aid, sid, layer, style, ls);
            return ProfInfo(c, id);
        }

        [Cmd("create_layout_profile")]
        public static object Layout(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var name = a.Str("name", c.Get<Alignment>(aid).Name + " - Rasante");
            var id = Profile.CreateByLayout(name, aid, Layer(c, a.Str("layer", "C-ROAD-PROF")),
                Style(c, c.Civ.Styles.ProfileStyles, a.Str("style"), "perfil"),
                Style(c, c.Civ.Styles.LabelSetStyles.ProfileLabelSetStyles, a.Str("label_set"), "etiquetas de perfil"));
            var p = c.Get<Profile>(id, true);
            var pvis = a.List("pvis");
            if (pvis.Count < 2) throw new McpException("'pvis' necesita al menos 2 vértices [estación, cota, (longitud_curva)].");
            double defL = a.Num("curve_length", 0);
            for (int i = 0; i < pvis.Count; i++)
            {
                var v = pvis[i] as List<object> ?? throw new McpException("Cada PVI debe ser [estación, cota] o [estación, cota, L].");
                double st = Args.ToD(v[0], "pvis"), z = Args.ToD(v[1], "pvis");
                double L = v.Count > 2 && v[2] != null ? Args.ToD(v[2], "pvis") : defL;
                bool interior = i > 0 && i < pvis.Count - 1;
                if (interior && L > 0) p.PVIs.AddPVISymParabola(st, z, L);
                else p.PVIs.AddPVI(st, z);
            }
            return ProfInfo(c, id);
        }

        [Cmd("profile_elevations")]
        public static object Elev(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var p = c.Get<Profile>(ProfileId(c, aid, a.ReqStr("profile")));
            var stations = a.Nums("stations");
            if (stations.Count == 0)
            {
                double step = a.Num("interval", 20);
                for (double s = p.StartingStation; s <= p.EndingStation + 1e-6; s += step) stations.Add(s);
                if (stations.Count == 0 || stations[stations.Count - 1] < p.EndingStation - 1e-6) stations.Add(p.EndingStation);
            }
            var res = new List<object>();
            foreach (var s in stations)
            {
                try { res.Add(D("station", R(s, 3), "elevation", R(p.ElevationAt(s), 3))); }
                catch { res.Add(D("station", R(s, 3), "elevation", null)); }
            }
            return D("profile", p.Name, "values", res);
        }

        [Cmd("create_profile_view")]
        public static object View(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var al = c.Get<Alignment>(aid);
            var name = a.Str("name", "PV - " + al.Name);
            var id = ProfileView.Create(aid, new Point3d(a.ReqNum("x"), a.ReqNum("y"), 0), name,
                Style(c, c.Civ.Styles.ProfileViewBandSetStyles, a.Str("band_set"), "conjunto de bandas"),
                Style(c, c.Civ.Styles.ProfileViewStyles, a.Str("style"), "vista de perfil"));
            var pv = c.Get<ProfileView>(id);
            var ext = pv.GeometricExtents;
            return D("name", pv.Name, "handle", H(id), "extents", D("min", P(ext.MinPoint), "max", P(ext.MaxPoint)));
        }
    }
}
