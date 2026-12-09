// Ensamblajes (secciones típicas), subensamblajes y obras lineales (corredores).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using Autodesk.Civil.Runtime;
using static Civil3DMcp.U;
using Surface = Autodesk.Civil.DatabaseServices.Surface;
using CPoint = Autodesk.Civil.DatabaseServices.Point;

namespace Civil3DMcp.Handlers
{
    public static class Corridors
    {
        // ------------------------------------------------------------------ ensamblajes
        static Dictionary<string, object> SubInfo(Ctx c, ObjectId id)
        {
            var s = c.Get<Subassembly>(id);
            var prms = new Dictionary<string, object>();
            foreach (ParamDouble p in s.ParamsDouble) prms[p.Key] = R(p.Value, 4);
            foreach (ParamLong p in s.ParamsLong) prms[p.Key] = p.Value;
            foreach (ParamBool p in s.ParamsBool) prms[p.Key] = p.Value;
            foreach (ParamString p in s.ParamsString) prms[p.Key] = p.Value;
            return D("name", s.Name, "handle", H(id), "side", s.HasSide ? s.Side.ToString() : null, "parameters", prms);
        }

        static Dictionary<string, object> AsmInfo(Ctx c, ObjectId id)
        {
            var asm = c.Get<Assembly>(id);
            var groups = new List<object>();
            foreach (AssemblyGroup g in asm.Groups)
                groups.Add(D("name", g.Name, "subassemblies", Ids(g.GetSubassemblyIds()).Select(s => (object)SubInfo(c, s)).ToList()));
            return D("name", asm.Name, "handle", H(id), "groups", groups);
        }

        [Cmd("list_assemblies")]
        public static object List(Ctx c, Args a) => Assemblies(c).Select(i => (object)AsmInfo(c, i)).ToList();

        [Cmd("get_assembly_info")]
        public static object Get(Ctx c, Args a) => AsmInfo(c, AssemblyId(c, a.ReqStr("assembly")));

        static void SetParams(Subassembly s, Dictionary<string, object> prms)
        {
            foreach (var kv in prms)
            {
                bool done = false;
                foreach (ParamDouble p in s.ParamsDouble)
                    if (string.Equals(p.Key, kv.Key, StringComparison.OrdinalIgnoreCase)) { p.Value = Args.ToD(kv.Value, kv.Key); done = true; }
                if (!done) foreach (ParamLong p in s.ParamsLong)
                    if (string.Equals(p.Key, kv.Key, StringComparison.OrdinalIgnoreCase)) { p.Value = (int)Args.ToD(kv.Value, kv.Key); done = true; }
                if (!done) foreach (ParamBool p in s.ParamsBool)
                    if (string.Equals(p.Key, kv.Key, StringComparison.OrdinalIgnoreCase)) { p.Value = Convert.ToBoolean(kv.Value, CultureInfo.InvariantCulture); done = true; }
                if (!done) foreach (ParamString p in s.ParamsString)
                    if (string.Equals(p.Key, kv.Key, StringComparison.OrdinalIgnoreCase)) { p.Value = Convert.ToString(kv.Value, CultureInfo.InvariantCulture); done = true; }
                if (!done)
                {
                    var keys = s.ParamsDouble.Cast<ParamDouble>().Select(p => p.Key)
                        .Concat(s.ParamsLong.Cast<ParamLong>().Select(p => p.Key))
                        .Concat(s.ParamsBool.Cast<ParamBool>().Select(p => p.Key))
                        .Concat(s.ParamsString.Cast<ParamString>().Select(p => p.Key));
                    throw new McpException($"El subensamblaje '{s.Name}' no tiene el parámetro '{kv.Key}'. Parámetros: {string.Join(", ", keys)}");
                }
            }
        }

        /// <summary>Punto exterior superior del subensamblaje: donde se engancha el siguiente.</summary>
        static CPoint OuterTop(Subassembly s, bool left)
        {
            CPoint best = null;
            foreach (CPoint p in s.Points)
            {
                if (best == null) { best = p; continue; }
                double o = left ? -p.Offset : p.Offset, ob = left ? -best.Offset : best.Offset;
                if (o > ob + 1e-6 || (Math.Abs(o - ob) <= 1e-6 && p.Elevation > best.Elevation)) best = p;
            }
            return best;
        }

        static readonly List<Dictionary<string, object>> DefaultComponents = new List<Dictionary<string, object>>
        {
            D("class", "LaneSuperelevationAOR", "side", "right"),
            D("class", "BasicSideSlopeCutDitch", "side", "right"),
            D("class", "LaneSuperelevationAOR", "side", "left"),
            D("class", "BasicSideSlopeCutDitch", "side", "left"),
        };

        [Cmd("create_assembly")]
        public static object CreateAssembly(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            if (Assemblies(c).Any(i => string.Equals(c.Get<Assembly>(i).Name, name, StringComparison.OrdinalIgnoreCase)))
                throw new McpException($"Ya existe el ensamblaje '{name}'.");
            var at = new Point3d(a.Num("x", 0), a.Num("y", 0), 0);
            var asmId = c.Civ.AssemblyCollection.Add(name, AssemblyType.UndividedCrownedRoad, at);
            var asm = c.Get<Assembly>(asmId, true);
            var comps = a.List("components").Cast<Dictionary<string, object>>().ToList();
            if (comps.Count == 0) comps = DefaultComponents;
            var lastBySide = new Dictionary<string, Subassembly>();
            var created = new List<object>();
            int k = 0;
            foreach (var comp in comps)
            {
                var ca = new Args(comp);
                var cls = ca.ReqStr("class");
                if (!cls.Contains(".")) cls = "Subassembly." + cls;
                var side = ca.Str("side", "right").ToLowerInvariant().StartsWith("l") || ca.Str("side", "").ToLowerInvariant().StartsWith("i") ? "left" : "right";
                var subName = ca.Str("name", $"{cls.Split('.').Last()} - {(side == "left" ? "Izq" : "Der")} ({++k})");
                var sid = c.Civ.SubassemblyCollection.ImportStockSubassembly(subName, cls, at);
                var sub = c.Get<Subassembly>(sid, true);
                if (sub.HasSide) sub.Side = side == "left" ? SubassemblySideType.Left : SubassemblySideType.Right;
                if (comp.TryGetValue("parameters", out var po) && po is Dictionary<string, object> prms) SetParams(sub, prms);
                if (lastBySide.TryGetValue(side, out var prev))
                    asm.AddSubassembly(sid, OuterTop(prev, side == "left"));
                else
                    asm.AddSubassembly(sid);
                lastBySide[side] = c.Get<Subassembly>(sid);
                created.Add(subName);
            }
            return AsmInfo(c, asmId);
        }

        [Cmd("set_subassembly_parameters")]
        public static object SetSubParams(Ctx c, Args a)
        {
            var sub = c.Get<Subassembly>(ReqHandle(c, a.ReqStr("subassembly")), true);
            SetParams(sub, a.Dict("parameters"));
            return SubInfo(c, sub.ObjectId);
        }

        // ------------------------------------------------------------------ obras lineales
        static Dictionary<string, object> CorInfo(Ctx c, ObjectId id)
        {
            var cor = c.Get<Corridor>(id);
            var bls = new List<object>();
            foreach (Baseline bl in cor.Baselines)
            {
                var regs = new List<object>();
                foreach (BaselineRegion r in bl.BaselineRegions)
                    regs.Add(D("name", r.Name, "start", R(r.StartStation, 3), "end", R(r.EndStation, 3),
                               "assembly", NameOf(c, r.AssemblyId),
                               "frequency_tangents", R(r.AppliedAssemblySetting.FrequencyAlongTangents, 3),
                               "frequency_curves", R(r.AppliedAssemblySetting.FrequencyAlongCurves, 3)));
                bls.Add(D("name", bl.Name, "alignment", NameOf(c, bl.AlignmentId), "profile", NameOf(c, bl.ProfileId), "regions", regs));
            }
            var surfs = new List<object>();
            foreach (CorridorSurface cs in cor.CorridorSurfaces) surfs.Add(D("name", cs.Name, "surface_handle", H(cs.SurfaceId)));
            return D("name", cor.Name, "handle", H(id), "out_of_date", cor.IsOutOfDate, "baselines", bls, "surfaces", surfs);
        }

        [Cmd("list_corridors")]
        public static object ListCor(Ctx c, Args a) => Corridors(c).Select(i => (object)CorInfo(c, i)).ToList();

        [Cmd("get_corridor_info")]
        public static object GetCor(Ctx c, Args a) => CorInfo(c, CorridorId(c, a.ReqStr("corridor")));

        [Cmd("create_corridor")]
        public static object CreateCor(Ctx c, Args a)
        {
            var aid = AlignmentId(c, a.ReqStr("alignment"));
            var pid = ProfileId(c, aid, a.ReqStr("profile"));
            var asmId = AssemblyId(c, a.ReqStr("assembly"));
            var al = c.Get<Alignment>(aid);
            var name = a.Str("name", "OL - " + al.Name);
            var id = c.Civ.CorridorCollection.Add(name, "BL - " + al.Name, aid, pid, "RG - 1", asmId);
            var cor = c.Get<Corridor>(id, true);
            double freq = a.Num("frequency", 10);
            ObjectId targetSurf = a.Has("target_surface") ? SurfaceId(c, a.Str("target_surface")) : ObjectId.Null;
            int targetsSet = 0;
            foreach (Baseline bl in cor.Baselines)
                foreach (BaselineRegion r in bl.BaselineRegions)
                {
                    if (a.Has("start_station")) r.StartStation = a.ReqNum("start_station");
                    if (a.Has("end_station")) r.EndStation = a.ReqNum("end_station");
                    var s = r.AppliedAssemblySetting;
                    s.FrequencyAlongTangents = freq;
                    s.FrequencyAlongCurves = a.Num("frequency_curves", freq / 2);
                    s.FrequencyAlongSpirals = a.Num("frequency_curves", freq / 2);
                    s.FrequencyAlongProfileCurves = a.Num("frequency_curves", freq / 2);
                    s.AppliedAtHorizontalGeometryPoints = true;
                    s.AppliedAtProfileGeometryPoints = true;
                    if (!targetSurf.IsNull)
                    {
                        var targets = r.GetTargets();
                        foreach (SubassemblyTargetInfo t in targets)
                            if (t.TargetType == SubassemblyLogicalNameType.Surface)
                            {
                                t.TargetIds = Coll(new[] { targetSurf });
                                targetsSet++;
                            }
                        r.SetTargets(targets);
                    }
                }
            cor.Rebuild();
            var res = CorInfo(c, id);
            res["surface_targets_set"] = targetsSet;
            return res;
        }

        [Cmd("rebuild_corridor")]
        public static object Rebuild(Ctx c, Args a)
        {
            var cor = c.Get<Corridor>(CorridorId(c, a.ReqStr("corridor")), true);
            cor.Rebuild();
            return CorInfo(c, cor.ObjectId);
        }

        [Cmd("create_corridor_surface")]
        public static object CorSurface(Ctx c, Args a)
        {
            var cor = c.Get<Corridor>(CorridorId(c, a.ReqStr("corridor")), true);
            var name = a.Str("name", cor.Name + " - " + string.Join("+", a.Strs("link_codes").DefaultIfEmpty("Top")));
            var cs = a.Has("style")
                ? cor.CorridorSurfaces.Add(name, Style(c, c.Civ.Styles.SurfaceStyles, a.Str("style"), "superficie"))
                : cor.CorridorSurfaces.Add(name);
            var codes = a.Strs("link_codes");
            if (codes.Count == 0) codes.Add("Top");
            foreach (var code in codes) cs.AddLinkCode(code, a.Bool("add_as_breaklines", true));
            foreach (var code in a.Strs("feature_line_codes")) cs.AddFeatureLineCode(code);
            if (a.Bool("extents_boundary", true)) cs.Boundaries.AddCorridorExtentsBoundary("Contorno");
            cor.Rebuild();
            return D("corridor", cor.Name, "surface", cs.Name, "surface_handle", H(cs.SurfaceId), "link_codes", codes);
        }
    }
}
