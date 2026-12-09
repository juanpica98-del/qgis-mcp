// Registro de comandos ([Cmd("nombre")]) y contexto de ejecución (documento bloqueado + transacción).
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.Civil.ApplicationServices;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Civil3DMcp
{
    [AttributeUsage(AttributeTargets.Method)]
    public sealed class CmdAttribute : Attribute
    {
        public string Name { get; }
        public bool NeedsDocument { get; set; } = true;
        public CmdAttribute(string name) { Name = name; }
    }

    public sealed class Ctx
    {
        public Document Doc;
        public Database Db;
        public Editor Ed;
        public CivilDocument Civ;
        public Transaction Tr;

        public T Get<T>(ObjectId id, bool write = false) where T : DBObject
        {
            var o = Tr.GetObject(id, write ? OpenMode.ForWrite : OpenMode.ForRead, false, true);
            return o as T ?? throw new McpException($"El objeto {id.Handle} no es {typeof(T).Name} (es {o.GetType().Name}).");
        }
    }

    public static class Dispatcher
    {
        static readonly Dictionary<string, (MethodInfo m, CmdAttribute a)> _cmds = Build();

        public static int Count => _cmds.Count;
        public static IEnumerable<string> Names => _cmds.Keys.OrderBy(k => k);

        static Dictionary<string, (MethodInfo, CmdAttribute)> Build()
        {
            var d = new Dictionary<string, (MethodInfo, CmdAttribute)>(StringComparer.Ordinal);
            foreach (var t in typeof(Dispatcher).Assembly.GetTypes())
                foreach (var m in t.GetMethods(BindingFlags.Public | BindingFlags.Static))
                {
                    var a = m.GetCustomAttribute<CmdAttribute>();
                    if (a != null) d[a.Name] = (m, a);
                }
            return d;
        }

        public static object Run(string command, Args args)
        {
            if (!_cmds.TryGetValue(command, out var entry))
                throw new McpException($"Comando desconocido '{command}'. Disponibles: {string.Join(", ", Names)}");
            var (m, a) = entry;
            var doc = AcApp.DocumentManager.MdiActiveDocument;
            if (doc == null)
            {
                if (a.NeedsDocument) throw new McpException("No hay ningún dibujo abierto en Civil 3D.");
                return Invoke(m, new Ctx(), args);
            }
            using (doc.LockDocument())
            {
                var ctx = new Ctx { Doc = doc, Db = doc.Database, Ed = doc.Editor };
                try { ctx.Civ = CivilApplication.ActiveDocument; } catch { /* AutoCAD sin Civil */ }
                if (a.NeedsDocument && ctx.Civ == null)
                    throw new McpException("El dibujo activo no es un documento de Civil 3D.");
                using (var tr = doc.Database.TransactionManager.StartTransaction())
                {
                    ctx.Tr = tr;
                    var result = Invoke(m, ctx, args);
                    tr.Commit();
                    try { doc.Editor.UpdateScreen(); } catch { }
                    return result;
                }
            }
        }

        static object Invoke(MethodInfo m, Ctx ctx, Args args)
        {
            try { return m.Invoke(null, new object[] { ctx, args }); }
            catch (TargetInvocationException ex) when (ex.InnerException != null)
            {
                System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(ex.InnerException).Throw();
                throw;
            }
        }
    }
}
