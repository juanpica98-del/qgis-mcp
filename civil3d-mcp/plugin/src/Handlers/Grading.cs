// Sitios y líneas características (explanaciones).
using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil;
using Autodesk.Civil.DatabaseServices;
using static Civil3DMcp.U;

namespace Civil3DMcp.Handlers
{
    public static class Grading
    {
        [Cmd("list_sites")]
        public static object ListSites(Ctx c, Args a) => Sites(c).Select(i => c.Get<Site>(i)).Select(s => (object)D(
            "name", s.Name, "handle", H(s.ObjectId),
            "alignments", Ids(s.GetAlignmentIds()).Count(), "feature_lines", Ids(s.GetFeatureLineIds()).Count(),
            "parcels", Ids(s.GetParcelIds()).Count())).ToList();

        [Cmd("create_site")]
        public static object CreateSite(Ctx c, Args a)
        {
            var id = SiteId(c, a.ReqStr("name"));
            return D("name", c.Get<Site>(id).Name, "handle", H(id));
        }

        static Dictionary<string, object> FlInfo(Ctx c, ObjectId id, bool detail)
        {
            var f = c.Get<FeatureLine>(id);
            var d = D("name", f.Name, "handle", H(id), "site", f.SiteId.IsNull ? null : NameOf(c, f.SiteId),
                      "length_2d", R(f.Length2D, 3), "length_3d", R(f.Length3D, 3), "style", f.StyleName);
            if (detail)
            {
                var pts = f.GetPoints(FeatureLinePointType.AllPoints);
                d["points"] = pts.Cast<Point3d>().Select(P).ToList();
                var zs = pts.Cast<Point3d>().Select(p => p.Z).ToList();
                if (zs.Count > 0) { d["z_min"] = R(zs.Min(), 3); d["z_max"] = R(zs.Max(), 3); }
            }
            return d;
        }

        [Cmd("list_feature_lines")]
        public static object List(Ctx c, Args a) => FeatureLines(c).Select(i => (object)FlInfo(c, i, false)).ToList();

        [Cmd("get_feature_line_info")]
        public static object Get(Ctx c, Args a) =>
            FlInfo(c, Find(c, a.ReqStr("feature_line"), FeatureLines(c), "la línea característica"), true);

        [Cmd("create_feature_line")]
        public static object Create(Ctx c, Args a)
        {
            var src = ReqHandle(c, a.ReqStr("polyline"));
            var name = a.Str("name", "LC " + H(src));
            var site = SiteId(c, a.Str("site"));
            var id = site.IsNull ? FeatureLine.Create(name, src) : FeatureLine.Create(name, src, site);
            var f = c.Get<FeatureLine>(id, true);
            if (a.Has("style")) f.StyleId = Style(c, c.Civ.Styles.FeatureLineStyles, a.Str("style"), "línea característica");
            if (a.Has("surface")) f.AssignElevationsFromSurface(SurfaceId(c, a.Str("surface")), a.Bool("insert_intermediate_points", true));
            if (a.Bool("erase_polyline", false)) c.Tr.GetObject(src, OpenMode.ForWrite).Erase();
            return FlInfo(c, id, true);
        }

        [Cmd("feature_line_elevations_from_surface")]
        public static object FromSurface(Ctx c, Args a)
        {
            var id = Find(c, a.ReqStr("feature_line"), FeatureLines(c), "la línea característica");
            var f = c.Get<FeatureLine>(id, true);
            f.AssignElevationsFromSurface(SurfaceId(c, a.ReqStr("surface")), a.Bool("insert_intermediate_points", true));
            return FlInfo(c, id, true);
        }

        [Cmd("set_feature_line_elevations")]
        public static object SetElev(Ctx c, Args a)
        {
            var id = Find(c, a.ReqStr("feature_line"), FeatureLines(c), "la línea característica");
            var f = c.Get<FeatureLine>(id, true);
            var pts = f.GetPoints(FeatureLinePointType.AllPoints);
            double? raise = a.NumOpt("raise_by");
            var elevs = a.Nums("elevations");
            for (int i = 0; i < pts.Count; i++)
            {
                double z = raise.HasValue ? pts[i].Z + raise.Value : (i < elevs.Count ? elevs[i] : pts[i].Z);
                f.SetPointElevation(i, z);
            }
            return FlInfo(c, id, true);
        }
    }
}
