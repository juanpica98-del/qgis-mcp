// Servidor TCP local. Cada línea JSON recibida se ejecuta en el hilo principal de AutoCAD
// (a través de un Control de WinForms creado en ese hilo) y se responde con otra línea JSON.
using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace Civil3DMcp
{
    public sealed class Bridge
    {
        readonly int _port;
        readonly string _token;
        readonly Control _ui;          // creado en el hilo principal: Invoke() ejecuta allí
        TcpListener _listener;
        Thread _thread;
        volatile bool _running;

        public int Port => _port;
        public bool Running => _running;
        public event Action<string> Log;

        public Bridge(int port, string token, Control uiControl)
        {
            _port = port;
            _token = token ?? "";
            _ui = uiControl;
        }

        public void Start()
        {
            if (_running) return;
            _listener = new TcpListener(IPAddress.Loopback, _port);   // sólo conexiones locales
            _listener.Start();
            _running = true;
            _thread = new Thread(AcceptLoop) { IsBackground = true, Name = "Civil3DMcp" };
            _thread.Start();
        }

        public void Stop()
        {
            _running = false;
            try { _listener?.Stop(); } catch { }
        }

        void AcceptLoop()
        {
            while (_running)
            {
                TcpClient client;
                try { client = _listener.AcceptTcpClient(); }
                catch { if (!_running) return; continue; }
                var t = new Thread(() => Serve(client)) { IsBackground = true };
                t.Start();
            }
        }

        void Serve(TcpClient client)
        {
            using (client)
            {
                try
                {
                    var ns = client.GetStream();
                    var reader = new StreamReader(ns, new UTF8Encoding(false));
                    var writer = new StreamWriter(ns, new UTF8Encoding(false)) { AutoFlush = true, NewLine = "\n" };
                    string line;
                    while ((line = reader.ReadLine()) != null)
                    {
                        if (line.Trim().Length == 0) continue;
                        writer.WriteLine(Handle(line));
                    }
                }
                catch (IOException) { }
                catch (ObjectDisposedException) { }
            }
        }

        string Handle(string line)
        {
            object id = null;
            try
            {
                var req = Json.Parse(line) as Dictionary<string, object>
                          ?? throw new McpException("La petición debe ser un objeto JSON.");
                req.TryGetValue("id", out id);
                if (_token.Length > 0)
                {
                    req.TryGetValue("token", out var tok);
                    if (!string.Equals(tok as string, _token, StringComparison.Ordinal))
                        throw new McpException("Token inválido (CIVIL3D_MCP_TOKEN).");
                }
                var command = req.TryGetValue("command", out var c) ? c as string : null;
                if (string.IsNullOrEmpty(command)) throw new McpException("Falta 'command'.");
                var prms = req.TryGetValue("params", out var p) && p is Dictionary<string, object> pd
                    ? pd : new Dictionary<string, object>();

                object result = null;
                Exception error = null;
                // Ejecuta en el hilo principal de Civil 3D y espera el resultado.
                _ui.Invoke(new MethodInvoker(() =>
                {
                    try { result = Dispatcher.Run(command, new Args(prms)); }
                    catch (Exception ex) { error = ex; }
                }));
                if (error != null) throw error;
                Log?.Invoke(command);
                return Json.Serialize(new Dictionary<string, object> { ["id"] = id, ["status"] = "ok", ["result"] = result });
            }
            catch (Exception ex)
            {
                var e = ex;
                while (e is System.Reflection.TargetInvocationException && e.InnerException != null) e = e.InnerException;
                string msg = e is McpException ? e.Message : e.GetType().Name + ": " + e.Message;
                return Json.Serialize(new Dictionary<string, object> { ["id"] = id, ["status"] = "error", ["error"] = msg });
            }
        }
    }

    /// <summary>Error de uso (parámetro inválido, objeto inexistente...): el mensaje llega tal cual a Claude.</summary>
    public sealed class McpException : Exception
    {
        public McpException(string message) : base(message) { }
    }
}
