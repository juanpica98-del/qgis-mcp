// Dibujo, capas, entidades genéricas, vista, estilos y ejecución de comandos.
using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using Autodesk.Civil.DatabaseServices.Styles;
using Autodesk.Civil.Settings;
using static Civil3DMcp.U;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;
using AcEntity = Autodesk.AutoCAD.DatabaseServices.Entity;
using CivEntity = Autodesk.Civil.DatabaseServices.Entity;

namespace Civil3DMcp.Handlers
{
    public static class General
    {
        [Cmd("ping", NeedsDocument = false)]
        public static object Ping(Ctx c, Args a) => D(
            "ok", true,
            "autocad_version", AcApp.Version.ToString(),
            "plugin_version", typeof(General).Assembly.GetName().Version.ToString(),
            "runtime", System.Runtime.InteropServices.RuntimeInformation.FrameworkDescription,
            "drawing", c.Doc?.Name,
            "commands", Dispatcher.Count,
            "run_command_allowed", Plugin.AllowCommands);

        [Cmd("get_drawing_info")]
        public static object DrawingInfo(Ctx c, Args a)
        {
            var uz = c.Civ.Settings.DrawingSettings.UnitZoneSettings;
            c.Db.UpdateExt(true);
            var msCount = ModelSpace(c).Cast<ObjectId>().Count();
            return D(
                "name", System.IO.Path.GetFileName(c.Doc.Name), "path", c.Doc.Name,
                "is_named", c.Db.Filename != null && c.Doc.IsNamedDrawing,
                "coordinate_system", uz.CoordinateSystemCode,
                "drawing_units", uz.DrawingUnits.ToString(), "angular_units", uz.AngularUnits.ToString(),
                "drawing_scale", uz.DrawingScale, "insunits", c.Db.Insunits.ToString(),
                "extents", D("min", P(c.Db.Extmin), "max", P(c.Db.Extmax)),
                "current_layer", NameOf(c, c.Db.Clayer),
                "counts", D(
                    "modelspace_entities", msCount,
                    "cogo_points", c.Civ.CogoPoints.Count,
                    "point_groups", c.Civ.PointGroups.Count,
                    "surfaces", Surfaces(c).Count(),
                    "alignments", Alignments(c).Count(),
                    "sites", Sites(c).Count(),
                    "corridors", Corridors(c).Count(),
                    "assemblies", Assemblies(c).Count(),
                    "pipe_networks", Networks(c).Count()));
        }

        [Cmd("search_coordinate_systems")]
        public static object SearchCs(Ctx c, Args a)
        {
            var q = a.Str("query", "").Trim();
            var codes = SettingsUnitZone.GetAllCodes();
            var hits = codes.Where(k => q.Length == 0 || k.IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0)
                            .Take(a.Int("limit", 50)).ToList();
            return D("total_codes", codes.Length, "matches", hits);
        }

        [Cmd("set_coordinate_system")]
        public static object SetCs(Ctx c, Args a)
        {
            var code = a.ReqStr("code");
            var all = SettingsUnitZone.GetAllCodes();
            var exact = all.FirstOrDefault(k => string.Equals(k, code, StringComparison.OrdinalIgnoreCase));
            if (exact == null)
                throw new McpException($"Código '{code}' no encontrado. Sugerencias: " +
                    string.Join(", ", all.Where(k => k.IndexOf(code, StringComparison.OrdinalIgnoreCase) >= 0).Take(20)));
            c.Civ.Settings.DrawingSettings.UnitZoneSettings.CoordinateSystemCode = exact;
            return D("coordinate_system", exact);
        }

        // ---------------------------------------------------------------- capas
        [Cmd("list_layers")]
        public static object ListLayers(Ctx c, Args a)
        {
            var lt = c.Get<LayerTable>(c.Db.LayerTableId);
            var res = new List<object>();
            foreach (ObjectId id in lt)
            {
                var l = c.Get<LayerTableRecord>(id);
                res.Add(D("name", l.Name, "color", l.Color.ColorIndex, "on", !l.IsOff, "frozen", l.IsFrozen,
                          "locked", l.IsLocked, "current", id == c.Db.Clayer));
            }
            return res;
        }

        [Cmd("create_layer")]
        public static object CreateLayer(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            var id = Layer(c, name, (short)a.Int("color", 7));
            var l = c.Get<LayerTableRecord>(id, true);
            if (a.Has("color")) l.Color = Autodesk.AutoCAD.Colors.Color.FromColorIndex(Autodesk.AutoCAD.Colors.ColorMethod.ByAci, (short)a.Int("color", 7));
            if (a.Has("on")) l.IsOff = !a.Bool("on", true);
            if (a.Has("locked")) l.IsLocked = a.Bool("locked", false);
            if (a.Bool("set_current", false)) c.Db.Clayer = id;
            return D("name", l.Name, "current", c.Db.Clayer == id);
        }

        // ---------------------------------------------------------------- entidades
        static Dictionary<string, object> Describe(Ctx c, ObjectId id, bool detail)
        {
            var o = c.Tr.GetObject(id, OpenMode.ForRead, false, true);
            var d = D("handle", H(id), "type", o.GetType().Name);
            if (o is AcEntity e) d["layer"] = e.Layer;
            if (o is CivEntity ce) { d["name"] = ce.Name; try { d["style"] = ce.StyleName; } catch { } }
            if (!detail) return d;
            switch (o)
            {
                case Polyline pl:
                    d["closed"] = pl.Closed; d["length"] = R(pl.Length); d["elevation"] = pl.Elevation;
                    if (pl.Closed) d["area"] = R(pl.Area);
                    d["vertices"] = Enumerable.Range(0, pl.NumberOfVertices).Select(i => P(pl.GetPoint3dAt(i))).ToList();
                    break;
                case Polyline3d p3:
                    d["closed"] = p3.Closed; d["length"] = R(p3.Length);
                    d["vertices"] = p3.Cast<ObjectId>().Select(v => P(c.Get<PolylineVertex3d>(v).Position)).ToList();
                    break;
                case Line ln: d["start"] = P(ln.StartPoint); d["end"] = P(ln.EndPoint); d["length"] = R(ln.Length); break;
                case Circle ci: d["center"] = P(ci.Center); d["radius"] = R(ci.Radius); break;
                case DBText t: d["text"] = t.TextString; d["position"] = P(t.Position); break;
                case MText mt: d["text"] = mt.Contents; d["position"] = P(mt.Location); break;
                case BlockReference br: d["block"] = br.Name; d["position"] = P(br.Position); d["rotation"] = br.Rotation; break;
                case CogoPoint cp:
                    d["number"] = cp.PointNumber; d["xyz"] = P(cp.Location); d["raw_description"] = cp.RawDescription;
                    break;
                case TinSurface s:
                    var g = s.GetGeneralProperties();
                    d["points"] = g.NumberOfPoints; d["z_min"] = R(g.MinimumElevation); d["z_max"] = R(g.MaximumElevation);
                    break;
                case Alignment al:
                    d["length"] = R(al.Length); d["start_station"] = R(al.StartingStation); d["end_station"] = R(al.EndingStation);
                    break;
            }
            if (o is AcEntity ge)
            {
                try { var ext = ge.GeometricExtents; d["extents"] = D("min", P(ext.MinPoint), "max", P(ext.MaxPoint)); } catch { }
            }
            return d;
        }

        [Cmd("list_entities")]
        public static object ListEntities(Ctx c, Args a)
        {
            var type = a.Str("type");
            var layer = a.Str("layer");
            int limit = a.Int("limit", 200), offset = a.Int("offset", 0), n = 0;
            var res = new List<object>();
            var counts = new Dictionary<string, int>();
            foreach (ObjectId id in ModelSpace(c))
            {
                var e = c.Get<AcEntity>(id);
                var tn = e.GetType().Name;
                counts[tn] = counts.TryGetValue(tn, out var k) ? k + 1 : 1;
                if (type != null && !tn.Equals(type, StringComparison.OrdinalIgnoreCase) &&
                    !id.ObjectClass.DxfName.Equals(type, StringComparison.OrdinalIgnoreCase)) continue;
                if (layer != null && !e.Layer.Equals(layer, StringComparison.OrdinalIgnoreCase)) continue;
                if (n++ < offset || res.Count >= limit) continue;
                res.Add(Describe(c, id, false));
            }
            return D("total_matching", n, "returned", res.Count, "entities", res, "types_in_modelspace", counts);
        }

        [Cmd("get_entity")]
        public static object GetEntity(Ctx c, Args a) => Describe(c, ReqHandle(c, a.ReqStr("handle")), true);

        [Cmd("delete_entities")]
        public static object Delete(Ctx c, Args a)
        {
            var done = new List<string>();
            foreach (var h in a.Strs("handles"))
            {
                var id = ReqHandle(c, h);
                c.Tr.GetObject(id, OpenMode.ForWrite).Erase();
                done.Add(h);
            }
            return D("deleted", done);
        }

        [Cmd("get_selection")]
        public static object Selection(Ctx c, Args a)
        {
            var r = c.Ed.SelectImplied();
            if (r.Status != PromptStatus.OK || r.Value == null) return D("count", 0, "entities", new List<object>());
            var ids = r.Value.GetObjectIds();
            return D("count", ids.Length, "entities", ids.Take(a.Int("limit", 200)).Select(i => Describe(c, i, false)).ToList());
        }

        // ---------------------------------------------------------------- dibujo básico
        [Cmd("draw_polyline")]
        public static object DrawPolyline(Ctx c, Args a)
        {
            var pts = a.Points("points");
            if (pts.Count < 2) throw new McpException("Se necesitan al menos 2 puntos.");
            bool closed = a.Bool("closed", false);
            bool is3d = a.Bool("three_d", pts.Any(p => Math.Abs(p.Z - pts[0].Z) > 1e-9));
            ObjectId id;
            if (is3d)
            {
                var pl = new Polyline3d(Poly3dType.SimplePoly, P3(pts), closed);
                id = AddToModel(c, pl, a.Str("layer"));
            }
            else
            {
                var pl = new Polyline();
                for (int i = 0; i < pts.Count; i++) pl.AddVertexAt(i, new Point2d(pts[i].X, pts[i].Y), 0, 0, 0);
                pl.Closed = closed;
                pl.Elevation = a.Num("elevation", pts[0].Z);
                id = AddToModel(c, pl, a.Str("layer"));
            }
            return D("handle", H(id), "type", is3d ? "Polyline3d" : "Polyline", "vertices", pts.Count);
        }

        [Cmd("add_text")]
        public static object AddText(Ctx c, Args a)
        {
            var mt = new MText
            {
                Contents = a.ReqStr("text"),
                Location = new Point3d(a.ReqNum("x"), a.ReqNum("y"), 0),
                TextHeight = a.Num("height", 2.5),
                Rotation = a.Num("rotation_deg", 0) * Math.PI / 180,
                Attachment = AttachmentPoint.MiddleCenter
            };
            return D("handle", H(AddToModel(c, mt, a.Str("layer"))));
        }

        // ---------------------------------------------------------------- vista
        static void Zoom(Ctx c, Point3d min, Point3d max, double margin = 0.05)
        {
            using (var view = c.Ed.GetCurrentView())
            {
                double w = Math.Max(max.X - min.X, 1e-6), h = Math.Max(max.Y - min.Y, 1e-6);
                view.CenterPoint = new Point2d((min.X + max.X) / 2, (min.Y + max.Y) / 2);
                view.Width = w * (1 + margin * 2);
                view.Height = h * (1 + margin * 2);
                view.Target = Point3d.Origin;
                view.ViewDirection = Vector3d.ZAxis;
                c.Ed.SetCurrentView(view);
            }
        }

        [Cmd("zoom")]
        public static object ZoomCmd(Ctx c, Args a)
        {
            if (a.Has("handle"))
            {
                var e = c.Get<AcEntity>(ReqHandle(c, a.Str("handle")));
                var ext = e.GeometricExtents;
                Zoom(c, ext.MinPoint, ext.MaxPoint, 0.15);
                return D("zoom", "entity");
            }
            if (a.Has("x_min"))
            {
                Zoom(c, new Point3d(a.ReqNum("x_min"), a.ReqNum("y_min"), 0), new Point3d(a.ReqNum("x_max"), a.ReqNum("y_max"), 0), 0);
                return D("zoom", "window");
            }
            c.Db.UpdateExt(true);
            Zoom(c, c.Db.Extmin, c.Db.Extmax);
            return D("zoom", "extents", "min", P(c.Db.Extmin), "max", P(c.Db.Extmax));
        }

        // ---------------------------------------------------------------- estilos
        static TreeNodeCollectionBase StyleCollection(Ctx c, string kind)
        {
            var s = c.Civ.Styles;
            switch ((kind ?? "").ToLowerInvariant().Replace(" ", "_"))
            {
                case "point": return s.PointStyles;
                case "surface": return s.SurfaceStyles;
                case "alignment": return s.AlignmentStyles;
                case "profile": return s.ProfileStyles;
                case "profile_view": return s.ProfileViewStyles;
                case "profile_view_band_set": return s.ProfileViewBandSetStyles;
                case "section": return s.SectionStyles;
                case "section_view": return s.SectionViewStyles;
                case "sample_line": return s.SampleLineStyles;
                case "corridor": return s.CorridorStyles;
                case "assembly": return s.AssemblyStyles;
                case "code_set": return s.CodeSetStyles;
                case "feature_line": return s.FeatureLineStyles;
                case "grading": return s.GradingStyles;
                case "parcel": return s.ParcelStyles;
                case "pipe": return s.PipeStyles;
                case "structure": return s.StructureStyles;
                case "parts_list": return s.PartsListSet;
                case "marker": return s.MarkerStyles;
                case "alignment_label_set": return s.LabelSetStyles.AlignmentLabelSetStyles;
                case "profile_label_set": return s.LabelSetStyles.ProfileLabelSetStyles;
                default:
                    throw new McpException("Tipo de estilo no válido. Use: point, surface, alignment, profile, profile_view, " +
                        "profile_view_band_set, section, section_view, sample_line, corridor, assembly, code_set, feature_line, " +
                        "grading, parcel, pipe, structure, parts_list, marker, alignment_label_set, profile_label_set.");
            }
        }

        internal static TreeNodeCollectionBase Styles(Ctx c, string kind) => StyleCollection(c, kind);

        [Cmd("list_styles")]
        public static object ListStyles(Ctx c, Args a)
        {
            var kind = a.ReqStr("kind");
            return D("kind", kind, "styles", StyleNames(c, StyleCollection(c, kind)));
        }

        // ---------------------------------------------------------------- archivo y comandos
        [Cmd("save_drawing")]
        public static object Save(Ctx c, Args a)
        {
            var path = a.Str("path");
            if (string.IsNullOrWhiteSpace(path))
            {
                if (!c.Doc.IsNamedDrawing) throw new McpException("El dibujo no tiene nombre todavía: indique 'path' (…\\archivo.dwg).");
                path = c.Doc.Name;
            }
            c.Db.SaveAs(path, DwgVersion.Current);
            return D("saved", path);
        }

        [Cmd("run_command")]
        public static object RunCommand(Ctx c, Args a)
        {
            if (!Plugin.AllowCommands)
                throw new McpException("run_command está bloqueado. El usuario debe escribir MCPCOMANDOS en Civil 3D " +
                                       "(o definir CIVIL3D_MCP_ALLOW_COMMANDS=1) para permitirlo.");
            var cmd = a.ReqStr("command").TrimEnd();
            // Se encola: se ejecuta cuando Civil 3D queda libre (asíncrono). Espacio final = Enter.
            c.Doc.SendStringToExecute(cmd + " ", true, false, a.Bool("echo", true));
            return D("queued", cmd, "note", "El comando se ejecuta de forma asíncrona; si pide datos, el usuario debe responder en Civil 3D.");
        }
    }
}
