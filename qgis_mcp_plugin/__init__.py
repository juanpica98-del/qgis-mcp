"""Complemento QGIS MCP: permite que Claude controle QGIS a través del Model Context Protocol."""


def classFactory(iface):  # noqa: N802
    from .plugin import QgisMcpPlugin
    return QgisMcpPlugin(iface)
