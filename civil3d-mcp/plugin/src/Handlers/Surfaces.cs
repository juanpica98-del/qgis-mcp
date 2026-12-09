// Superficies: creación, datos de definición, análisis, etiquetas y volúmenes.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil;
using Autodesk.Civil.DatabaseServices;
using static Civil3DMcp.U;
using Surface = Autodesk.Civil.DatabaseServices.Surface;

namespace Civil3DMcp.Handlers
{
    public static class Surfaces
    {
        static Dictionary<string, object> Info(Ctx c, ObjectId id)
        {
            var s = c.Get<Surface>(id);
            var d = D("name", s.Name, "handle", H(id), "type", s.GetType().Name, "style", s.StyleName, "layer", s.Layer);
            try
            {
                var g = s.GetGeneralProperties();
                d["points"] = g.NumberOfPoints;
                d["z_min"] = R(g.MinimumElevation); d["z_max"] = R(g.MaximumElevation); d["z_mean"] = R(g.MeanElevation);
                d["extents"] = D("x_min", R(g.MinimumCoordinateX), "y_min", R(g.MinimumCoordinateY),
                                 "x_max", R(g.MaximumCoordinateX), "y_max", R(g.MaximumCoordinateY));
            }
            catch (Exception ex) { d["general_error"] = ex.Message; }
            if (s is TinSurface tin)
            {
                try
                {
                    var t = tin.GetTerrainProperties();
                    d["area_2d"] = R(t.SurfaceArea2D); d["area_3d"] = R(t.SurfaceArea3D);
                    d["slope_mean_pct"] = R(t.MeanGradeOrSlope * 100, 2); d["slope_max_pct"] = R(t.MaximumGradeOrSlope * 100, 2);
                }
                catch { }
            }
            if (s is TinVolumeSurface vs)
            {
                var v = vs.GetVolumeProperties();
                d["volume"] = D("cut", R(v.UnadjustedCutVolume, 3), "fill", R(v.UnadjustedFillVolume, 3), "net", R(v.UnadjustedNetVolume, 3),
                                "cut_adjusted", R(v.AdjustedCutVolume, 3), "fill_adjusted", R(v.AdjustedFillVolume, 3),
                                "net_adjusted", R(v.AdjustedNetVolume, 3));
            }
            d["out_of_date"] = s.IsOutOfDate;
            return d;
        }

        [Cmd("list_surfaces")]
        public static object List(Ctx c, Args a) => Surfaces(c).Select(i => (object)Info(c, i)).ToList();

        [Cmd("get_surface_info")]
        public static object Get(Ctx c, Args a) => Info(c, SurfaceId(c, a.ReqStr("surface")));

        static TinSurface Tin(Ctx c, Args a, bool write = true)
        {
            var id = SurfaceId(c, a.ReqStr("surface"));
            return c.Get<Surface>(id, write) as TinSurface
                   ?? throw new McpException("La superficie debe ser TIN para esta operación.");
        }

        [Cmd("create_surface")]
        public static object Create(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            if (Surfaces(c).Any(i => string.Equals(c.Get<Surface>(i).Name, name, StringComparison.OrdinalIgnoreCase)))
                throw new McpException($"Ya existe una superficie llamada '{name}'.");
            var id = TinSurface.Create(c.Db, name);
            var s = c.Get<TinSurface>(id, true);
            s.StyleId = Style(c, c.Civ.Styles.SurfaceStyles, a.Str("style"), "superficie");
            if (a.Has("layer")) s.LayerId = Layer(c, a.Str("layer"));
            if (a.Has("description")) s.Description = a.Str("description");
            return Info(c, id);
        }

        [Cmd("create_surface_from_file")]
        public static object FromFile(Ctx c, Args a)
        {
            var path = a.ReqStr("path");
            if (!File.Exists(path)) throw new McpException($"No existe '{path}'.");
            var ext = Path.GetExtension(path).ToLowerInvariant();
            var name = a.Str("name", Path.GetFileNameWithoutExtension(path));
            ObjectId id;
            switch (ext)
            {
                case ".xml":
                    id = a.Has("landxml_surface")
                        ? TinSurface.CreateFromLandXML(c.Db, name, path, a.Str("landxml_surface"))
                        : TinSurface.CreateFromLandXML(c.Db, name, path);
                    break;
                case ".tin":
                    id = TinSurface.CreateFromTin(c.Db, path);
                    break;
                default:   // .tif, .dem, .asc, .flt, .img ... como archivo DEM dentro de una TIN
                    id = TinSurface.Create(c.Db, name);
                    var tin = c.Get<TinSurface>(id, true);
                    if (a.Has("coordinate_system"))
                        tin.DEMFilesDefinition.AddDEMFile(path, a.Str("coordinate_system"), a.Has("null_elevation"), a.Num("null_elevation", 0));
                    else
                        tin.DEMFilesDefinition.AddDEMFile(path);
                    break;
            }
            var s = c.Get<Surface>(id, true);
            if (a.Has("style")) s.StyleId = Style(c, c.Civ.Styles.SurfaceStyles, a.Str("style"), "superficie");
            return Info(c, id);
        }

        [Cmd("add_surface_points")]
        public static object AddPoints(Ctx c, Args a)
        {
            var s = Tin(c, a);
            int n = 0;
            foreach (var g in a.Strs("point_groups"))
            {
                s.PointGroupsDefinition.AddPointGroup(PointGroupId(c, g));
                n++;
            }
            var pts = a.Points("points", false);
            if (pts.Count > 0) s.AddVertices(P3(pts));
            if (n == 0 && pts.Count == 0) throw new McpException("Indique 'point_groups' y/o 'points'.");
            s.Rebuild();
            return Info(c, s.ObjectId);
        }

        [Cmd("add_surface_breaklines")]
        public static object Breaklines(Ctx c, Args a)
        {
            var s = Tin(c, a);
            var ids = Coll(a.Strs("handles").Select(h => ReqHandle(c, h)));
            double mid = a.Num("mid_ordinate", 0.1), max = a.Num("supplementing_distance", 100),
                   weed = a.Num("weeding_distance", 0), ang = a.Num("weeding_angle", 0);
            switch (a.Str("kind", "standard").ToLowerInvariant())
            {
                case "proximity": s.BreaklinesDefinition.AddProximityBreaklines(ids, mid); break;
                case "non_destructive": s.BreaklinesDefinition.AddNonDestructiveBreaklines(ids, mid); break;
                default: s.BreaklinesDefinition.AddStandardBreaklines(ids, mid, max, weed, ang); break;
            }
            s.Rebuild();
            return Info(c, s.ObjectId);
        }

        [Cmd("add_surface_boundary")]
        public static object Boundary(Ctx c, Args a)
        {
            var s = Tin(c, a);
            SurfaceBoundaryType t;
            switch (a.Str("type", "outer").ToLowerInvariant())
            {
                case "hide": t = SurfaceBoundaryType.Hide; break;
                case "show": t = SurfaceBoundaryType.Show; break;
                case "data_clip": t = SurfaceBoundaryType.DataClip; break;
                default: t = SurfaceBoundaryType.Outer; break;
            }
            bool nd = a.Bool("non_destructive", true);
            double mid = a.Num("mid_ordinate", 0.1);
            if (a.Has("handle"))
                s.BoundariesDefinition.AddBoundaries(Coll(new[] { ReqHandle(c, a.Str("handle")) }), mid, t, nd);
            else
            {
                var pts = a.Points("points");
                if (pts[0].DistanceTo(pts[pts.Count - 1]) > 1e-6) pts.Add(pts[0]);
                s.BoundariesDefinition.AddBoundaries(P3(pts), mid, t, nd);
            }
            s.Rebuild();
            return Info(c, s.ObjectId);
        }

        [Cmd("add_surface_contours")]
        public static object Contours(Ctx c, Args a)
        {
            var s = Tin(c, a);
            var ids = Coll(a.Strs("handles").Select(h => ReqHandle(c, h)));
            s.ContoursDefinition.AddContours(ids, a.Num("mid_ordinate", 0.1), a.Num("supplementing_distance", 100),
                                             a.Num("weeding_distance", 0), a.Num("weeding_angle", 0));
            s.Rebuild();
            return Info(c, s.ObjectId);
        }

        [Cmd("set_surface_style")]
        public static object SetStyle(Ctx c, Args a)
        {
            var s = c.Get<Surface>(SurfaceId(c, a.ReqStr("surface")), true);
            s.StyleId = Style(c, c.Civ.Styles.SurfaceStyles, a.ReqStr("style"), "superficie");
            return D("surface", s.Name, "style", s.StyleName);
        }

        [Cmd("rebuild_surface")]
        public static object Rebuild(Ctx c, Args a)
        {
            var s = c.Get<Surface>(SurfaceId(c, a.ReqStr("surface")), true);
            s.Rebuild();
            return Info(c, s.ObjectId);
        }

        [Cmd("surface_elevations")]
        public static object Elevations(Ctx c, Args a)
        {
            var s = c.Get<Surface>(SurfaceId(c, a.ReqStr("surface")));
            var res = new List<object>();
            foreach (var p in a.Points("points"))
            {
                try
                {
                    res.Add(D("x", R(p.X), "y", R(p.Y), "z", R(s.FindElevationAtXY(p.X, p.Y)),
                              "slope_pct", R(s.FindSlopeAtXY(p.X, p.Y) * 100, 2)));
                }
                catch { res.Add(D("x", R(p.X), "y", R(p.Y), "z", null, "note", "fuera de la superficie")); }
            }
            return res;
        }

        [Cmd("sample_surface_along_line")]
        public static object Along(Ctx c, Args a)
        {
            var s = c.Get<Surface>(SurfaceId(c, a.ReqStr("surface")));
            var p1 = new Point3d(a.ReqNum("x1"), a.ReqNum("y1"), 0);
            var p2 = new Point3d(a.ReqNum("x2"), a.ReqNum("y2"), 0);
            var pts = s.FindPointsAlongLine(new LineSegment3d(p1, p2));
            var res = new List<object>();
            foreach (Point3d p in pts) res.Add(D("distance", R(new Point2d(p.X, p.Y).GetDistanceTo(new Point2d(p1.X, p1.Y)), 3), "z", R(p.Z)));
            return D("length", R(p1.DistanceTo(p2), 3), "samples", res);
        }

        [Cmd("compute_volumes")]
        public static object Volumes(Ctx c, Args a)
        {
            var baseId = SurfaceId(c, a.ReqStr("base_surface"));
            var compId = SurfaceId(c, a.ReqStr("comparison_surface"));
            var name = a.Str("name", $"VOL {c.Get<Surface>(baseId).Name} - {c.Get<Surface>(compId).Name}");
            name = UniqueName(Surfaces(c).Select(i => c.Get<Surface>(i).Name), name);
            var vid = TinVolumeSurface.Create(name, baseId, compId);
            var vs = c.Get<TinVolumeSurface>(vid, true);
            var res = Info(c, vid);
            if (a.Has("polygon"))
            {
                var poly = a.Points("polygon");
                if (poly[0].DistanceTo(poly[poly.Count - 1]) > 1e-6) poly.Add(poly[0]);
                var b = vs.GetBoundedVolumes(P3(poly));
                res["bounded_volume"] = D("cut", R(b.Cut, 3), "fill", R(b.Fill, 3), "net", R(b.Net, 3));
            }
            return res;
        }

        [Cmd("add_surface_labels")]
        public static object Labels(Ctx c, Args a)
        {
            var sid = SurfaceId(c, a.ReqStr("surface"));
            var kind = a.Str("kind", "spot_elevation").ToLowerInvariant();
            var made = new List<string>();
            foreach (var p in a.Points("points"))
            {
                var p2 = new Point2d(p.X, p.Y);
                var id = kind.StartsWith("slope") ? SurfaceSlopeLabel.Create(sid, p2) : SurfaceElevationLabel.Create(sid, p2);
                made.Add(H(id));
            }
            return D("kind", kind, "labels", made);
        }
    }
}
