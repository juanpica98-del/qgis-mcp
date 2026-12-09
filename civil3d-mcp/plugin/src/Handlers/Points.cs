// Puntos COGO y grupos de puntos.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using static Civil3DMcp.U;

namespace Civil3DMcp.Handlers
{
    public static class Points
    {
        static Dictionary<string, object> Pt(CogoPoint p) => D(
            "number", p.PointNumber, "name", p.PointName, "x", R(p.Easting), "y", R(p.Northing), "z", R(p.Elevation),
            "raw_description", p.RawDescription, "full_description", p.FullDescription, "handle", H(p.ObjectId));

        [Cmd("create_points")]
        public static object Create(Ctx c, Args a)
        {
            var created = new List<object>();
            foreach (var o in a.List("points"))
            {
                var p = Args.ToPoint(o, "points");
                string desc = "", name = null;
                if (o is Dictionary<string, object> d)
                {
                    if (d.TryGetValue("description", out var de) && de != null) desc = Convert.ToString(de, CultureInfo.InvariantCulture);
                    if (d.TryGetValue("name", out var nm) && nm != null) name = Convert.ToString(nm, CultureInfo.InvariantCulture);
                }
                else if (o is List<object> l && l.Count > 3 && l[3] != null) desc = Convert.ToString(l[3], CultureInfo.InvariantCulture);
                var id = c.Civ.CogoPoints.Add(p, desc, a.Bool("use_description_keys", true), false, true);
                var cp = c.Get<CogoPoint>(id, true);
                if (!string.IsNullOrEmpty(name)) cp.PointName = name;
                created.Add(cp.PointNumber);
            }
            if (a.Has("point_group")) AddNumbersToGroup(c, a.Str("point_group"), created.Cast<uint>());
            return D("created", created.Count, "numbers", created);
        }

        static void AddNumbersToGroup(Ctx c, string group, IEnumerable<uint> numbers)
        {
            var gid = GetOrCreateGroup(c, group);
            var pg = c.Get<PointGroup>(gid, true);
            var q = pg.GetQuery() as StandardPointGroupQuery ?? new StandardPointGroupQuery();
            var extra = string.Join(",", numbers);
            q.IncludeNumbers = string.IsNullOrEmpty(q.IncludeNumbers) ? extra : q.IncludeNumbers + "," + extra;
            pg.SetQuery(q);
            pg.Update();
        }

        static ObjectId GetOrCreateGroup(Ctx c, string name) =>
            c.Civ.PointGroups.Contains(name) ? c.Civ.PointGroups[name] : c.Civ.PointGroups.Add(name);

        [Cmd("list_point_file_formats")]
        public static object Formats(Ctx c, Args a)
        {
            var res = new List<object>();
            foreach (PointFileFormat f in PointFileFormatCollection.GetPointFileFormats(c.Db))
                res.Add(D("name", f.Name, "extension", f.FileExtension, "delimiter", f.Delimiter));
            return res;
        }

        [Cmd("import_points")]
        public static object Import(Ctx c, Args a)
        {
            var path = a.ReqStr("path");
            if (!File.Exists(path)) throw new McpException($"No existe el archivo '{path}'.");
            var want = a.Str("format", "PNEZD (comma delimited)");
            PointFileFormat fmt = null;
            var all = PointFileFormatCollection.GetPointFileFormats(c.Db);
            foreach (PointFileFormat f in all)
                if (string.Equals(f.Name, want, StringComparison.OrdinalIgnoreCase)) { fmt = f; break; }
            if (fmt == null)
                foreach (PointFileFormat f in all)
                    if (f.Name.IndexOf(want, StringComparison.OrdinalIgnoreCase) >= 0) { fmt = f; break; }
            if (fmt == null) throw new McpException($"Formato '{want}' no encontrado (vea list_point_file_formats).");
            uint n = a.Has("point_group")
                ? CogoPointCollection.ImportPoints(path, fmt, GetOrCreateGroup(c, a.Str("point_group")))
                : CogoPointCollection.ImportPoints(path, fmt);
            return D("imported", n, "format", fmt.Name, "total_points", c.Civ.CogoPoints.Count);
        }

        static IEnumerable<CogoPoint> Select(Ctx c, string group)
        {
            if (string.IsNullOrWhiteSpace(group))
            {
                foreach (ObjectId id in c.Civ.CogoPoints) yield return c.Get<CogoPoint>(id);
                yield break;
            }
            var pg = c.Get<PointGroup>(PointGroupId(c, group));
            foreach (var num in pg.GetPointNumbers())
                yield return c.Get<CogoPoint>(c.Civ.CogoPoints.GetPointByPointNumber(num));
        }

        [Cmd("list_points")]
        public static object List(Ctx c, Args a)
        {
            int limit = a.Int("limit", 500), offset = a.Int("offset", 0);
            var all = Select(c, a.Str("point_group")).ToList();
            var desc = a.Str("description_contains");
            if (desc != null) all = all.Where(p => (p.RawDescription ?? "").IndexOf(desc, StringComparison.OrdinalIgnoreCase) >= 0).ToList();
            return D("total", all.Count, "points", all.Skip(offset).Take(limit).Select(Pt).ToList());
        }

        [Cmd("export_points")]
        public static object Export(Ctx c, Args a)
        {
            var path = a.ReqStr("path");
            var sep = a.Str("delimiter", ",");
            var sb = new StringBuilder();
            if (a.Bool("header", false)) sb.AppendLine(string.Join(sep, "P", "N", "E", "Z", "D"));
            int n = 0;
            foreach (var p in Select(c, a.Str("point_group")))
            {
                sb.AppendLine(string.Join(sep, p.PointNumber,
                    p.Northing.ToString("F4", CultureInfo.InvariantCulture), p.Easting.ToString("F4", CultureInfo.InvariantCulture),
                    p.Elevation.ToString("F4", CultureInfo.InvariantCulture), p.RawDescription));
                n++;
            }
            File.WriteAllText(path, sb.ToString(), new UTF8Encoding(false));
            return D("exported", n, "path", path, "format", "PNEZD");
        }

        [Cmd("edit_points")]
        public static object Edit(Ctx c, Args a)
        {
            var res = new List<object>();
            foreach (var o in a.List("points"))
            {
                var d = o as Dictionary<string, object> ?? throw new McpException("Cada elemento de 'points' debe ser un objeto con 'number'.");
                var pa = new Args(d);
                var id = c.Civ.CogoPoints.GetPointByPointNumber((uint)pa.Int("number", -1));
                var p = c.Get<CogoPoint>(id, true);
                if (pa.Has("x")) p.Easting = pa.ReqNum("x");
                if (pa.Has("y")) p.Northing = pa.ReqNum("y");
                if (pa.Has("z")) p.Elevation = pa.ReqNum("z");
                if (pa.Has("description")) p.RawDescription = pa.Str("description");
                if (pa.Has("name")) p.PointName = pa.Str("name");
                if (pa.Has("new_number")) p.Renumber((uint)pa.Int("new_number", 0));
                res.Add(Pt(p));
            }
            return D("edited", res.Count, "points", res);
        }

        [Cmd("create_point_group")]
        public static object CreateGroup(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            var id = GetOrCreateGroup(c, name);
            var pg = c.Get<PointGroup>(id, true);
            var q = new StandardPointGroupQuery
            {
                IncludeAllPoints = a.Bool("include_all", false),
                IncludeRawDescriptions = a.Str("include_raw_descriptions", ""),
                ExcludeRawDescriptions = a.Str("exclude_raw_descriptions", ""),
                IncludeNumbers = a.Str("include_numbers", ""),
                ExcludeNumbers = a.Str("exclude_numbers", ""),
                IncludeElevations = a.Str("include_elevations", ""),
                ExcludeElevations = a.Str("exclude_elevations", ""),
                IncludeNames = a.Str("include_names", ""),
            };
            pg.SetQuery(q);
            if (a.Has("point_style")) pg.PointStyleId = Style(c, c.Civ.Styles.PointStyles, a.Str("point_style"), "punto");
            pg.Update();
            return D("name", pg.Name, "points", pg.PointsCount);
        }

        [Cmd("list_point_groups")]
        public static object Groups(Ctx c, Args a) =>
            PointGroups(c).Select(i => c.Get<PointGroup>(i)).Select(g => (object)D("name", g.Name, "points", g.PointsCount,
                "is_all_points", g.IsAllPointsGroup)).ToList();
    }
}
