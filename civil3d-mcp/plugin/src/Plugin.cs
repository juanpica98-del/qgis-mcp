// Carga del complemento en Civil 3D y comandos de control.
//   MCPSTART / MCPSTOP / MCPESTADO   iniciar, detener y ver el puente con Claude
//   MCPCOMANDOS                      permitir/denegar run_command (ejecutar comandos arbitrarios)
using System;
using System.Windows.Forms;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.Runtime;
using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

[assembly: ExtensionApplication(typeof(Civil3DMcp.Plugin))]
[assembly: CommandClass(typeof(Civil3DMcp.Plugin))]

namespace Civil3DMcp
{
    public class Plugin : IExtensionApplication
    {
        static Control _ui;
        static Bridge _bridge;
        public static bool AllowCommands =
            Environment.GetEnvironmentVariable("CIVIL3D_MCP_ALLOW_COMMANDS") == "1";

        public void Initialize()
        {
            // Control invisible creado en el hilo principal: el puente TCP lo usa para Invoke().
            _ui = new Control();
            _ui.CreateControl();
            var h = _ui.Handle;   // fuerza la creación del handle de ventana
            if (Environment.GetEnvironmentVariable("CIVIL3D_MCP_AUTOSTART") != "0")
            {
                try { StartBridge(); }
                catch (System.Exception ex) { Write("Civil 3D MCP: no se pudo iniciar: " + ex.Message); }
            }
        }

        public void Terminate()
        {
            _bridge?.Stop();
        }

        static int Port
        {
            get
            {
                var s = Environment.GetEnvironmentVariable("CIVIL3D_MCP_PORT");
                return int.TryParse(s, out var p) && p > 0 ? p : 9877;
            }
        }

        static void StartBridge()
        {
            if (_bridge != null && _bridge.Running) return;
            _bridge = new Bridge(Port, Environment.GetEnvironmentVariable("CIVIL3D_MCP_TOKEN"), _ui);
            _bridge.Start();
            Write($"Civil 3D MCP: escuchando en 127.0.0.1:{_bridge.Port} (comandos libres: {(AllowCommands ? "sí" : "no")}).");
        }

        static void Write(string msg)
        {
            var doc = AcApp.DocumentManager.MdiActiveDocument;
            doc?.Editor.WriteMessage("\n" + msg + "\n");
        }

        [CommandMethod("MCPSTART", CommandFlags.Session)]
        public static void CmdStart()
        {
            try { StartBridge(); } catch (System.Exception ex) { Write("Civil 3D MCP: " + ex.Message); }
        }

        [CommandMethod("MCPSTOP", CommandFlags.Session)]
        public static void CmdStop()
        {
            _bridge?.Stop();
            Write("Civil 3D MCP: detenido.");
        }

        [CommandMethod("MCPESTADO", CommandFlags.Session)]
        public static void CmdStatus()
        {
            Write(_bridge != null && _bridge.Running
                ? $"Civil 3D MCP activo en 127.0.0.1:{_bridge.Port}. {Dispatcher.Count} comandos. run_command: {(AllowCommands ? "permitido" : "bloqueado")}."
                : "Civil 3D MCP detenido (MCPSTART para iniciar).");
        }

        [CommandMethod("MCPCOMANDOS", CommandFlags.Session)]
        public static void CmdToggleCommands()
        {
            AllowCommands = !AllowCommands;
            Write("Civil 3D MCP: run_command " + (AllowCommands ? "PERMITIDO (Claude puede ejecutar cualquier comando)." : "bloqueado."));
        }
    }
}
