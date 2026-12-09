using System;
using System.Collections.Generic;
using System.Globalization;
using System.Threading;
using Civil3DMcp;
using Civil3DMcp.Handlers;

static class Program
{
    static int fail;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine((ok ? "OK    " : "FALLO ") + name + (detail.Length > 0 ? "  " + detail : ""));
        if (!ok) fail++;
    }

    static void Areas(string n, IList<(double, double?)> s, double cut, double fill)
    {
        var (c, f) = Sections.SectionAreas(s);
        Check(n, Math.Abs(c - cut) < 1e-9 && Math.Abs(f - fill) < 1e-9, $"corte {c:F3} relleno {f:F3}");
    }

    static List<(double, double?)> Fn(Func<double, double?> f, double a, double b, double step)
    {
        var l = new List<(double, double?)>();
        for (double x = a; x <= b + 1e-9; x += step) l.Add((x, f(x)));
        return l;
    }

    static int Main()
    {
        // ---- JSON del protocolo
        var o = (Dictionary<string, object>)Json.Parse(
            "{\"id\":7,\"params\":{\"points\":[[1.5,-2e3,10],{\"x\":3}],\"t\":\"Á \\\"q\\\" \\u00f1\\n\",\"b\":true,\"n\":null}}");
        var p = (Dictionary<string, object>)o["params"];
        Check("JSON números", (double)o["id"] == 7 && (double)((List<object>)((List<object>)p["points"])[0])[1] == -2000);
        Check("JSON escapes y unicode", (string)p["t"] == "Á \"q\" ñ\n");
        Check("JSON bool y null", (bool)p["b"] && p["n"] == null);
        var s = Json.Serialize(new Dictionary<string, object> { ["a"] = 1.23456789, ["l"] = new List<object> { "x\ty", null, 3u }, ["nan"] = double.NaN });
        Check("JSON serializa", s == "{\"a\":1.234568,\"l\":[\"x\\ty\",null,3],\"nan\":null}", s);
        Check("JSON ida y vuelta", Json.Serialize(Json.Parse(s)) == s);
        try { Json.Parse("{\"a\":}"); Check("JSON inválido falla", false); } catch (FormatException) { Check("JSON inválido falla", true); }
        Thread.CurrentThread.CurrentCulture = new CultureInfo("es-CR");   // coma decimal
        Check("JSON independiente de la cultura", Json.Serialize(new List<object> { 0.5 }) == "[0.5]" && (double)Json.Parse("2.5") == 2.5);

        // ---- Áreas de corte y relleno (d = diseño − terreno)
        Areas("relleno uniforme 1 m × 10 m", Fn(x => 1, -5, 5, 0.5), 0, 10);
        Areas("corte uniforme 2 m × 12 m", Fn(x => -2, -6, 6, 1), 24, 0);
        Areas("cambio de signo -1 → +1", new List<(double, double?)> { (0, -1), (2, 1) }, 0.5, 0.5);
        Areas("ladera d = x/10", Fn(x => x / 10, -10, 10, 0.5), 5, 5);
        Areas("triángulo asimétrico -1 → +3", new List<(double, double?)> { (0, -1), (4, 3) }, 0.5, 4.5);
        Areas("tramo sin dato excluido", new List<(double, double?)> { (0, 1), (1, 1), (2, null), (3, 1), (4, 1) }, 0, 2);

        Console.WriteLine(fail == 0 ? "TODO CORRECTO" : $"{fail} FALLO(S)");
        return fail;
    }
}
