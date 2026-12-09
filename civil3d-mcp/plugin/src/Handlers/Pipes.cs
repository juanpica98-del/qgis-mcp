// Redes de tuberías por gravedad: listas de piezas, creación por vértices e informe.
using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using Autodesk.Civil.DatabaseServices.Styles;
using static Civil3DMcp.U;
using Surface = Autodesk.Civil.DatabaseServices.Surface;

namespace Civil3DMcp.Handlers
{
    public static class Pipes
    {
        static string SizeText(Ctx c, ObjectId sizeId, DomainType dom)
        {
            try
            {
                var ps = c.Get<PartSize>(sizeId);
                var rec = ps.SizeDataRecord;
                var ctx = dom == DomainType.Pipe ? PartContextType.PipeInnerDiameter : PartContextType.StructInnerDiameter;
                var f = rec.GetDataFieldBy(ctx);
                if (f?.Value != null) return $"{(dom == DomainType.Pipe ? "Ø int" : "Ø")} {f.Value}";
            }
            catch { }
            return H(sizeId);
        }

        static List<object> Families(Ctx c, PartsList pl, DomainType dom) =>
            Ids(pl.GetPartFamilyIdsByDomain(dom)).Select(fid =>
            {
                var fam = c.Get<PartFamily>(fid);
                var sizes = Enumerable.Range(0, fam.PartSizeCount).Select(i => (object)D("index", i, "size", SizeText(c, fam[i], dom))).ToList();
                return (object)D("family", fam.Description, "handle", H(fid), "type", fam.PartType.ToString(), "sizes", sizes);
            }).ToList();

        [Cmd("list_parts_lists")]
        public static object PartsLists(Ctx c, Args a)
        {
            var res = new List<object>();
            foreach (ObjectId id in c.Civ.Styles.PartsListSet)
            {
                var pl = c.Get<PartsList>(id);
                res.Add(D("name", pl.Name, "pipes", Families(c, pl, DomainType.Pipe), "structures", Families(c, pl, DomainType.Structure)));
            }
            return res;
        }

        static (ObjectId fam, ObjectId size) Pick(Ctx c, PartsList pl, DomainType dom, string family, int sizeIndex)
        {
            var fams = Ids(pl.GetPartFamilyIdsByDomain(dom)).ToList();
            if (fams.Count == 0) throw new McpException($"La lista de piezas '{pl.Name}' no tiene familias de {(dom == DomainType.Pipe ? "tuberías" : "estructuras")}.");
            var fid = fams[0];
            if (!string.IsNullOrWhiteSpace(family))
            {
                fid = fams.FirstOrDefault(f => c.Get<PartFamily>(f).Description.IndexOf(family, StringComparison.OrdinalIgnoreCase) >= 0);
                if (fid.IsNull) throw new McpException($"No hay familia que contenga '{family}' (vea list_parts_lists).");
            }
            var fam = c.Get<PartFamily>(fid);
            if (fam.PartSizeCount == 0) throw new McpException($"La familia '{fam.Description}' no tiene tamaños.");
            int idx = Math.Max(0, Math.Min(sizeIndex, fam.PartSizeCount - 1));
            return (fid, fam[idx]);
        }

        static Dictionary<string, object> NetInfo(Ctx c, ObjectId id)
        {
            var net = c.Get<Network>(id);
            var pipes = Ids(net.GetPipeIds()).Select(pid =>
            {
                var p = c.Get<Pipe>(pid);
                double r = p.InnerDiameterOrWidth / 2;
                return (object)D("name", p.Name, "handle", H(pid), "family", p.PartFamilyName,
                    "inner_diameter", R(p.InnerDiameterOrWidth, 4), "length_2d", R(p.Length2D, 3),
                    "slope_pct", R(p.Slope * 100, 3), "start_invert", R(p.StartPoint.Z - r, 3), "end_invert", R(p.EndPoint.Z - r, 3),
                    "start_structure", NameOf(c, p.StartStructureId), "end_structure", NameOf(c, p.EndStructureId),
                    "cover_start", R(p.CoverOfStartPoint, 3), "cover_end", R(p.CoverOfEndpoint, 3));
            }).ToList();
            var structs = Ids(net.GetStructureIds()).Select(sid =>
            {
                var s = c.Get<Structure>(sid);
                return (object)D("name", s.Name, "handle", H(sid), "family", s.PartFamilyName, "location", P(s.Location),
                    "rim", R(s.RimElevation, 3), "sump", R(s.SumpElevation, 3), "connected_pipes", s.ConnectedPipesCount);
            }).ToList();
            return D("name", net.Name, "handle", H(id), "parts_list", net.PartsListName,
                     "pipes", pipes, "structures", structs);
        }

        [Cmd("list_pipe_networks")]
        public static object List(Ctx c, Args a) => Networks(c).Select(i => (object)D("name", NameOf(c, i), "handle", H(i),
            "pipes", Ids(c.Get<Network>(i).GetPipeIds()).Count(), "structures", Ids(c.Get<Network>(i).GetStructureIds()).Count())).ToList();

        [Cmd("get_pipe_network_info")]
        public static object Get(Ctx c, Args a) => NetInfo(c, NetworkId(c, a.ReqStr("network")));

        [Cmd("create_pipe_network")]
        public static object Create(Ctx c, Args a)
        {
            var name = a.ReqStr("name");
            var plId = Style(c, c.Civ.Styles.PartsListSet, a.Str("parts_list"), "lista de piezas");
            if (plId.IsNull) throw new McpException("El dibujo no tiene listas de piezas (use una plantilla de Civil 3D).");
            var pl = c.Get<PartsList>(plId);
            var verts = a.Points("vertices");
            if (verts.Count < 2) throw new McpException("Se necesitan al menos 2 vértices (uno por estructura).");
            var (pFam, pSize) = Pick(c, pl, DomainType.Pipe, a.Str("pipe_family"), a.Int("pipe_size_index", 0));
            var (sFam, sSize) = Pick(c, pl, DomainType.Structure, a.Str("structure_family"), a.Int("structure_size_index", 0));
            var netId = Network.Create(c.Civ, ref name);
            var net = c.Get<Network>(netId, true);
            net.PartsListId = plId;
            Surface surf = a.Has("surface") ? c.Get<Surface>(SurfaceId(c, a.Str("surface"))) : null;
            if (surf != null) net.ReferenceSurfaceId = surf.ObjectId;
            if (a.Has("alignment")) net.ReferenceAlignmentId = AlignmentId(c, a.Str("alignment"));

            double depth = a.Num("invert_depth", 1.5);          // profundidad de la cota de batea bajo el terreno
            double minSlope = a.Num("min_slope_pct", 1.0) / 100;
            // Cotas de terreno en cada vértice (superficie o Z dado)
            var ground = verts.Select(v =>
            {
                if (surf == null) return v.Z;
                try { return surf.FindElevationAtXY(v.X, v.Y); } catch { return v.Z; }
            }).ToList();
            // Batea: profundidad mínima y pendiente mínima aguas abajo (del primer al último vértice)
            var inv = new double[verts.Count];
            for (int i = 0; i < verts.Count; i++)
            {
                inv[i] = ground[i] - depth;
                if (i > 0)
                {
                    double L = new Point2d(verts[i].X, verts[i].Y).GetDistanceTo(new Point2d(verts[i - 1].X, verts[i - 1].Y));
                    inv[i] = Math.Min(inv[i], inv[i - 1] - minSlope * L);
                }
            }
            var pipeSize = c.Get<PartSize>(pSize);
            double rad = 0.15;
            try { rad = Convert.ToDouble(pipeSize.SizeDataRecord.GetDataFieldBy(PartContextType.PipeInnerDiameter).Value) / 2; } catch { }

            var sIds = new List<ObjectId>();
            for (int i = 0; i < verts.Count; i++)
            {
                ObjectId sid = ObjectId.Null;
                net.AddStructure(sFam, sSize, new Point3d(verts[i].X, verts[i].Y, ground[i]), 0, ref sid, a.Bool("apply_rules", false));
                sIds.Add(sid);
            }
            for (int i = 0; i + 1 < verts.Count; i++)
            {
                ObjectId pid = ObjectId.Null;
                var seg = new LineSegment3d(new Point3d(verts[i].X, verts[i].Y, inv[i] + rad),
                                            new Point3d(verts[i + 1].X, verts[i + 1].Y, inv[i + 1] + rad));
                net.AddLinePipe(pFam, pSize, seg, ref pid, a.Bool("apply_rules", false));
                var p = c.Get<Pipe>(pid, true);
                p.ConnectToStructure(ConnectorPositionType.Start, sIds[i], true);
                p.ConnectToStructure(ConnectorPositionType.End, sIds[i + 1], true);
            }
            return NetInfo(c, netId);
        }
    }
}
