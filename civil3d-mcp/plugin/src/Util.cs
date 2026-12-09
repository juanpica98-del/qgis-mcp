// Búsqueda de objetos por nombre o handle, estilos, capas y serialización de geometría.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.Civil.DatabaseServices;
using Autodesk.Civil.DatabaseServices.Styles;
using CivEntity = Autodesk.Civil.DatabaseServices.Entity;
using AcEntity = Autodesk.AutoCAD.DatabaseServices.Entity;

namespace Civil3DMcp
{
    public static class U
    {
        public static Dictionary<string, object> D(params object[] kv)
        {
            var d = new Dictionary<string, object>();
            for (int i = 0; i + 1 < kv.Length; i += 2) d[(string)kv[i]] = kv[i + 1];
            return d;
        }

        public static double R(double v, int n = 4) => Math.Round(v, n);
        public static List<double> P(Point3d p) => new List<double> { R(p.X), R(p.Y), R(p.Z) };
        public static List<double> P(Point2d p) => new List<double> { R(p.X), R(p.Y) };
        public static string H(ObjectId id) => id.Handle.ToString();

        public static IEnumerable<ObjectId> Ids(System.Collections.IEnumerable col)
        {
            foreach (var o in col) if (o is ObjectId id) yield return id;
        }

        /// <summary>Objeto por handle hexadecimal ("1A2F").</summary>
        public static ObjectId ByHandle(Database db, string handle)
        {
            if (string.IsNullOrWhiteSpace(handle)) return ObjectId.Null;
            var h = handle.Trim().TrimStart('#');
            if (h.StartsWith("h:", StringComparison.OrdinalIgnoreCase)) h = h.Substring(2);
            if (!long.TryParse(h, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var v)) return ObjectId.Null;
            try
            {
                var id = db.GetObjectId(false, new Handle(v), 0);
                return id.IsValid && !id.IsErased ? id : ObjectId.Null;
            }
            catch { return ObjectId.Null; }
        }

        public static ObjectId ReqHandle(Ctx c, string handle)
        {
            var id = ByHandle(c.Db, handle);
            if (id.IsNull) throw new McpException($"No existe ningún objeto con handle '{handle}'.");
            return id;
        }

        public static string NameOf(Ctx c, ObjectId id)
        {
            var o = c.Tr.GetObject(id, OpenMode.ForRead, false, true);
            switch (o)
            {
                case CivEntity e: return e.Name;
                case PointGroup g: return g.Name;
                case StyleBase s: return s.Name;
                case LayerTableRecord l: return l.Name;
                default: return null;
            }
        }

        /// <summary>Busca entre candidatos por nombre (sin distinguir mayúsculas) o por handle.</summary>
        public static ObjectId Find(Ctx c, string key, IEnumerable<ObjectId> candidates, string kind)
        {
            if (string.IsNullOrWhiteSpace(key)) throw new McpException($"Indique el nombre o handle de {kind}.");
            var list = candidates.Where(i => i.IsValid && !i.IsErased).ToList();
            foreach (var id in list)
                if (string.Equals(NameOf(c, id), key, StringComparison.OrdinalIgnoreCase)) return id;
            var byH = ByHandle(c.Db, key);
            if (!byH.IsNull && list.Contains(byH)) return byH;
            var names = list.Select(i => NameOf(c, i)).Where(n => n != null).Take(40).ToList();
            throw new McpException($"No se encontró {kind} '{key}'. Existentes: {(names.Count > 0 ? string.Join(", ", names) : "(ninguno)")}");
        }

        // ---- Colecciones de objetos Civil ----------------------------------------------------
        public static IEnumerable<ObjectId> Surfaces(Ctx c) => Ids(c.Civ.GetSurfaceIds());
        public static IEnumerable<ObjectId> Alignments(Ctx c) => Ids(c.Civ.GetAlignmentIds());
        public static IEnumerable<ObjectId> Sites(Ctx c) => Ids(c.Civ.GetSiteIds());
        public static IEnumerable<ObjectId> Networks(Ctx c) => Ids(c.Civ.GetPipeNetworkIds());
        public static IEnumerable<ObjectId> PointGroups(Ctx c) => Ids(c.Civ.PointGroups);
        public static IEnumerable<ObjectId> Corridors(Ctx c) => Ids(c.Civ.CorridorCollection);
        public static IEnumerable<ObjectId> Assemblies(Ctx c) => Ids(c.Civ.AssemblyCollection);

        public static IEnumerable<ObjectId> Profiles(Ctx c, ObjectId alignId) =>
            Ids(c.Get<Alignment>(alignId).GetProfileIds());

        public static IEnumerable<ObjectId> FeatureLines(Ctx c)
        {
            foreach (var s in Sites(c))
                foreach (var f in Ids(c.Get<Site>(s).GetFeatureLineIds())) yield return f;
            foreach (var f in Ids(c.Civ.GetSitelessFeatureLineIds())) yield return f;
        }

        public static ObjectId SurfaceId(Ctx c, string key) => Find(c, key, Surfaces(c), "la superficie");
        public static ObjectId AlignmentId(Ctx c, string key) => Find(c, key, Alignments(c), "el eje (alineamiento)");
        public static ObjectId CorridorId(Ctx c, string key) => Find(c, key, Corridors(c), "la obra lineal (corredor)");
        public static ObjectId AssemblyId(Ctx c, string key) => Find(c, key, Assemblies(c), "el ensamblaje");
        public static ObjectId PointGroupId(Ctx c, string key) => Find(c, key, PointGroups(c), "el grupo de puntos");
        public static ObjectId NetworkId(Ctx c, string key) => Find(c, key, Networks(c), "la red de tuberías");

        public static ObjectId ProfileId(Ctx c, ObjectId alignId, string key) =>
            Find(c, key, Profiles(c, alignId), "el perfil");

        /// <summary>Sitio por nombre; si no existe y create=true, lo crea. Vacío = sin sitio.</summary>
        public static ObjectId SiteId(Ctx c, string name, bool create = true)
        {
            if (string.IsNullOrWhiteSpace(name)) return ObjectId.Null;
            foreach (var id in Sites(c))
                if (string.Equals(c.Get<Site>(id).Name, name, StringComparison.OrdinalIgnoreCase)) return id;
            if (!create) throw new McpException($"No existe el sitio '{name}'.");
            return Autodesk.Civil.DatabaseServices.Site.Create(c.Civ, name);
        }

        // ---- Estilos --------------------------------------------------------------------------
        /// <summary>Estilo por nombre; sin nombre: "Standard"/"Estándar" o el primero disponible.</summary>
        public static ObjectId Style(Ctx c, TreeNodeCollectionBase col, string name, string kind)
        {
            if (col.Count == 0) return ObjectId.Null;
            if (!string.IsNullOrWhiteSpace(name))
            {
                foreach (ObjectId id in col)
                    if (string.Equals(NameOf(c, id), name, StringComparison.OrdinalIgnoreCase)) return id;
                throw new McpException($"No existe el estilo de {kind} '{name}'. Disponibles: " +
                    string.Join(", ", col.Cast<ObjectId>().Select(i => NameOf(c, i)).Take(40)));
            }
            foreach (ObjectId id in col)
            {
                var n = NameOf(c, id);
                if (n == "Standard" || n == "Estándar" || n == "Basic" || n == "Básico") return id;
            }
            return col[0];
        }

        public static List<string> StyleNames(Ctx c, TreeNodeCollectionBase col) =>
            col.Cast<ObjectId>().Select(i => NameOf(c, i)).ToList();

        // ---- Capas ----------------------------------------------------------------------------
        public static ObjectId Layer(Ctx c, string name, short color = 7)
        {
            if (string.IsNullOrWhiteSpace(name)) return c.Db.Clayer;
            var lt = c.Get<LayerTable>(c.Db.LayerTableId);
            if (lt.Has(name)) return lt[name];
            SymbolUtilityServices.ValidateSymbolName(name, false);
            lt.UpgradeOpen();
            var rec = new LayerTableRecord
            {
                Name = name,
                Color = Autodesk.AutoCAD.Colors.Color.FromColorIndex(Autodesk.AutoCAD.Colors.ColorMethod.ByAci, color)
            };
            var id = lt.Add(rec);
            c.Tr.AddNewlyCreatedDBObject(rec, true);
            return id;
        }

        public static BlockTableRecord ModelSpace(Ctx c, bool write = false)
        {
            var bt = c.Get<BlockTable>(c.Db.BlockTableId);
            return c.Get<BlockTableRecord>(bt[BlockTableRecord.ModelSpace], write);
        }

        public static ObjectId AddToModel(Ctx c, AcEntity e, string layer = null)
        {
            var ms = ModelSpace(c, true);
            if (!string.IsNullOrWhiteSpace(layer)) e.LayerId = Layer(c, layer);
            var id = ms.AppendEntity(e);
            c.Tr.AddNewlyCreatedDBObject(e, true);
            return id;
        }

        public static ObjectIdCollection Coll(IEnumerable<ObjectId> ids)
        {
            var col = new ObjectIdCollection();
            foreach (var i in ids) col.Add(i);
            return col;
        }

        public static Point3dCollection P3(IEnumerable<Point3d> pts)
        {
            var col = new Point3dCollection();
            foreach (var p in pts) col.Add(p);
            return col;
        }

        public static string UniqueName(IEnumerable<string> existing, string baseName)
        {
            var set = new HashSet<string>(existing.Where(n => n != null), StringComparer.OrdinalIgnoreCase);
            if (!set.Contains(baseName)) return baseName;
            for (int i = 2; ; i++) if (!set.Contains($"{baseName} ({i})")) return $"{baseName} ({i})";
        }
    }
}
