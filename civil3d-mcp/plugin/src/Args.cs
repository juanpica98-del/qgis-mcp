// Acceso tipado a los parámetros JSON de cada comando.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Autodesk.AutoCAD.Geometry;

namespace Civil3DMcp
{
    public sealed class Args
    {
        readonly Dictionary<string, object> _d;
        public Args(Dictionary<string, object> d) { _d = d ?? new Dictionary<string, object>(); }

        public bool Has(string k) => _d.TryGetValue(k, out var v) && v != null;
        public object Raw(string k) => _d.TryGetValue(k, out var v) ? v : null;

        public string Str(string k, string def = null) => Has(k) ? Convert.ToString(_d[k], CultureInfo.InvariantCulture) : def;
        public string ReqStr(string k) => Str(k) ?? throw new McpException($"Falta el parámetro '{k}'.");

        public double Num(string k, double def) => Has(k) ? ToD(_d[k], k) : def;
        public double? NumOpt(string k) => Has(k) ? ToD(_d[k], k) : (double?)null;
        public double ReqNum(string k) => Has(k) ? ToD(_d[k], k) : throw new McpException($"Falta el parámetro '{k}'.");
        public int Int(string k, int def) => Has(k) ? (int)Math.Round(ToD(_d[k], k)) : def;
        public bool Bool(string k, bool def) => Has(k) ? (_d[k] is bool b ? b : Convert.ToBoolean(_d[k], CultureInfo.InvariantCulture)) : def;

        public List<object> List(string k) => Has(k) ? (_d[k] as List<object> ?? new List<object> { _d[k] }) : new List<object>();
        public List<string> Strs(string k) => List(k).Select(o => Convert.ToString(o, CultureInfo.InvariantCulture)).ToList();
        public List<double> Nums(string k) => List(k).Select(o => ToD(o, k)).ToList();
        public Dictionary<string, object> Dict(string k) => Has(k) ? _d[k] as Dictionary<string, object> ?? throw new McpException($"'{k}' debe ser un objeto.") : new Dictionary<string, object>();

        /// <summary>Lista de puntos [[x,y],[x,y,z]...] o [{"x":..,"y":..,"z":..}].</summary>
        public List<Point3d> Points(string k, bool required = true)
        {
            var l = List(k);
            if (required && l.Count == 0) throw new McpException($"Falta la lista de puntos '{k}'.");
            return l.Select(o => ToPoint(o, k)).ToList();
        }

        public static Point3d ToPoint(object o, string k = "punto")
        {
            if (o is List<object> a && a.Count >= 2)
                return new Point3d(ToD(a[0], k), ToD(a[1], k), a.Count > 2 && a[2] != null ? ToD(a[2], k) : 0);
            if (o is Dictionary<string, object> d)
            {
                double g(string n, double def = double.NaN) => d.TryGetValue(n, out var v) && v != null ? ToD(v, k) : def;
                double x = g("x", g("easting", g("este"))), y = g("y", g("northing", g("norte"))), z = g("z", g("elevation", g("cota", 0)));
                if (double.IsNaN(x) || double.IsNaN(y)) throw new McpException($"Punto sin x/y en '{k}'.");
                return new Point3d(x, y, z);
            }
            throw new McpException($"'{k}': cada punto debe ser [x, y] , [x, y, z] o {{\"x\":..,\"y\":..}}.");
        }

        public static double ToD(object o, string k)
        {
            try { return Convert.ToDouble(o, CultureInfo.InvariantCulture); }
            catch { throw new McpException($"'{k}' debe ser numérico (recibido: {o})."); }
        }
    }
}
