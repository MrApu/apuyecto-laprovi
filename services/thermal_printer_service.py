import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple, Any

from models.vale_impreso import ValeImpreso


# Comandos ESC/POS estándar para impresoras térmicas de 80mm (Xprinter XP-80T / XP-T80Q / XP-Q801K / POS-80)
ESC_INIT = b"\x1b\x40"                 # ESC @ - Reiniciar impresora
ESC_CODEPAGE_PC850 = b"\x1b\x74\x02"   # ESC t 2 - Tabla de caracteres PC850 (Multilingüe / Español)
ESC_ALIGN_LEFT = b"\x1b\x61\x00"       # ESC a 0
ESC_ALIGN_CENTER = b"\x1b\x61\x01"     # ESC a 1
ESC_BOLD_ON = b"\x1b\x45\x01"          # ESC E 1
ESC_BOLD_OFF = b"\x1b\x45\x00"         # ESC E 0
ESC_SIZE_NORMAL = b"\x1d\x21\x00"      # GS ! 0x00
ESC_SIZE_TALL = b"\x1d\x21\x01"        # GS ! 0x01 (doble altura sutil)
GS_CUT_PARTIAL_FEED = b"\x1d\x56\x42\x03"  # GS V B 3 - Avance y autocorte parcial (estándar Xprinter/POS-80)
GS_CUT_FULL = b"\x1d\x56\x00"          # GS V 0 - Corte total inmediato

DEFAULT_PRINTER_WIDTH_CHARS = 48
DEFAULT_PAPER_WIDTH_MM = 80.0

FUENTES_TICKET_DISPONIBLES = [
    "Arial",
    "Times New Roman",
    "Segoe UI",
    "Calibri",
    "Tahoma",
    "Verdana",
    "Consolas",
    "Courier New",
]
DEFAULT_FONT_FAMILY = "Arial"
DEFAULT_FONT_SIZE = 11
DEFAULT_FONT_BOLD = True
DEFAULT_TITLE_ALIGN = "LEFT"  # LEFT | CENTER | RIGHT (al costado deja espacio para sello)
DEFAULT_MARGIN_TOP_MM = 2.0
DEFAULT_MARGIN_BOTTOM_MM = 4.0
DEFAULT_TICKET_TEMPLATE = (
    "COMANDA\n"
    "Codigo: {CODIGO}\n"
    "Policia: {POLICIA}\n"
    "Atiende: {ATIENDE}\n"
    "Fecha: {FECHA}\n"
    "{SEPARADOR}\n"
    "1   VALE POLICIAL :\n"
    "    VALIDO HASTA EL\n"
    "    {VALIDO_HASTA}\n"
    "{SEPARADOR}"
)

DEFAULT_COBRANZA_FONT_FAMILY = "Arial"
DEFAULT_COBRANZA_FONT_SIZE = 10
DEFAULT_COBRANZA_FONT_BOLD = True
DEFAULT_COBRANZA_TITLE_ALIGN = "LEFT"
DEFAULT_COBRANZA_MARGIN_TOP_MM = 2.0
DEFAULT_COBRANZA_TEMPLATE = (
    "COBRANZAS PENDIENTES\n"
    "Sede: {SEDE}\n"
    "{FILTRO_FECHA}\n"
    "Emision: {FECHA_EMISION}\n"
    "{SEPARADOR}\n"
    "DEUDORES (TICKETS / TAPERS):\n"
    "{LISTA_DEUDORES}\n"
    "{SEPARADOR}\n"
    "Deudores: {TOTAL_DEUDORES}\n"
    "Tickets Debe: {TOTAL_TICKETS}\n"
    "Tapers Debe: {TOTAL_TAPERS}\n"
    "(No afecta dinero entregado)\n"
    "{SEPARADOR}"
)

DRIVER_RAW_ESCPOS = "RAW_ESCPOS"
DRIVER_WINDOWS_GDI = "DRIVER_GDI"

THERMAL_PRINTER_KEYWORDS = (
    "xprinter",
    "xp-80",
    "xp-t80",
    "xp-q80",
    "xp-n160",
    "pos-80",
    "pos80",
    "pos 80",
    "pos-58",
    "80mm",
    "thermal",
    "termica",
    "térmica",
    "receipt",
    "comanda",
    "epson tm",
    "bixolon",
    "star tsp",
    "generic / text",
)


@dataclass
class ThermalPrinterConfig:
    """Configuración preestablecida para impresora térmica 80mm tipo Xprinter / POS-80."""
    printer_name: str = ""
    driver_mode: str = DRIVER_RAW_ESCPOS
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS
    paper_width_mm: float = DEFAULT_PAPER_WIDTH_MM
    cut_type: str = "PARTIAL"  # PARTIAL | FULL
    feed_lines: int = 4
    corte_individual: bool = True
    copias_por_vale: int = 1
    font_family: str = DEFAULT_FONT_FAMILY
    font_size: int = DEFAULT_FONT_SIZE
    font_bold: bool = DEFAULT_FONT_BOLD
    title_align: str = DEFAULT_TITLE_ALIGN
    margin_top_mm: float = DEFAULT_MARGIN_TOP_MM
    template_text: str = DEFAULT_TICKET_TEMPLATE


@dataclass
class CobranzaPrintData:
    """Datos para imprimir lista de deudores activos de cobranzas (Tickets y Tapers) en 80mm."""
    sede: str = "LA PROVINCIAL RESTAURANTE"
    filtro_fecha_label: str = "Todas las fechas pendientes"
    fecha_emision: str = ""
    hora_emision: str = ""
    items: List[Dict[str, Any]] = field(default_factory=list)
    mostrar_fecha_fila: bool = True
    mostrar_tapers: bool = True
    mostrar_codigo: bool = False


def normalizar_texto_impresion(texto: str) -> str:
    """Limpia espacios y caracteres de control para impresora térmica."""
    if not texto:
        return ""
    reemplazos = {
        "\r": " ",
        "\n": " ",
        "\t": " ",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "—": "-",
        "–": "-",
    }
    res = str(texto)
    for k, v in reemplazos.items():
        res = res.replace(k, v)
    return " ".join(res.split())


def encode_escpos_text(texto: str) -> bytes:
    """Codifica a CP850 (tabla PC850 de Xprinter/POS-80) reemplazando símbolos no soportados."""
    return (texto or "").encode("cp850", errors="replace")


def formatear_fecha_hora_comanda(fecha_iso: str, hora_24_o_txt: str = "") -> str:
    """Convierte fecha YYYY-MM-DD + hora HH:MM -> 'DD-MM-YY hh:mm a. m./p. m.' como en el ticket físico."""
    fecha_txt = (fecha_iso or "").strip()
    try:
        dt_f = datetime.strptime(fecha_txt[:10], "%Y-%m-%d")
        fecha_corta = dt_f.strftime("%d-%m-%y")
    except Exception:
        fecha_corta = fecha_txt or datetime.now().strftime("%d-%m-%y")

    h_txt = (hora_24_o_txt or "").strip()
    if "a. m." in h_txt.lower() or "p. m." in h_txt.lower():
        return f"{fecha_corta} {h_txt}"

    try:
        partes = h_txt.split(":")
        hh = int(partes[0])
        mm = int(partes[1]) if len(partes) > 1 else 0
        sufijo = "p. m." if hh >= 12 else "a. m."
        hh_12 = hh % 12
        if hh_12 == 0:
            hh_12 = 12
        hora_fmt = f"{hh_12:02d}:{mm:02d} {sufijo}"
    except Exception:
        now = datetime.now()
        sufijo = "p. m." if now.hour >= 12 else "a. m."
        hh_12 = now.hour % 12 or 12
        hora_fmt = f"{hh_12:02d}:{now.minute:02d} {sufijo}"

    return f"{fecha_corta} {hora_fmt}"


def formatear_fecha_validez_corta(fecha_iso: str) -> str:
    """Convierte YYYY-MM-DD -> DD/MM/YY (ej: 15/01/27)."""
    fecha_txt = (fecha_iso or "").strip()
    try:
        dt_f = datetime.strptime(fecha_txt[:10], "%Y-%m-%d")
        return dt_f.strftime("%d/%m/%y")
    except Exception:
        return fecha_txt


def construir_lineas_ticket(
    vale: ValeImpreso,
    sep_eq: str,
    sep_dash: str,
    template_text: Optional[str] = None,
) -> List[str]:
    """Expande la plantilla editable del ticket sustituyendo variables manteniendo líneas en blanco del usuario."""
    fecha_hora = formatear_fecha_hora_comanda(vale.fecha_emision, vale.hora_emision)
    valido_hasta = formatear_fecha_validez_corta(vale.fecha_valido_hasta)
    policia_txt = normalizar_texto_impresion(vale.apellidos_impresos).upper()
    sin_nombre = bool(getattr(vale, "sin_nombre", False)) or (not policia_txt)
    atiende_txt = normalizar_texto_impresion(vale.atiende or "CAJA 1").upper()
    codigo_txt = normalizar_texto_impresion(vale.codigo).upper()

    plantilla = template_text if (template_text is not None and template_text.strip() != "") else DEFAULT_TICKET_TEMPLATE
    reemplazos = {
        "{CODIGO}": codigo_txt,
        "{codigo}": codigo_txt,
        "{POLICIA}": policia_txt,
        "{policia}": policia_txt,
        "{ATIENDE}": atiende_txt,
        "{atiende}": atiende_txt,
        "{FECHA}": fecha_hora,
        "{fecha}": fecha_hora,
        "{VALIDO_HASTA}": valido_hasta,
        "{valido_hasta}": valido_hasta,
        "{SEPARADOR}": sep_eq,
        "{separador}": sep_eq,
        "{SEPARADOR_GUION}": sep_dash,
        "{separador_guion}": sep_dash,
    }
    resultado: List[str] = []
    for raw_ln in str(plantilla).splitlines():
        if sin_nombre and ("{POLICIA}" in raw_ln or "{policia}" in raw_ln):
            continue
        ln = raw_ln
        for k, v in reemplazos.items():
            if k in ln:
                ln = ln.replace(k, v)
        resultado.append(ln.rstrip())
    return resultado


def _formatear_fecha_corta_corto(fecha_iso: str) -> str:
    txt = (fecha_iso or "").strip()
    if len(txt) == 10 and txt[4] == "-" and txt[7] == "-":
        return f"{txt[8:10]}/{txt[5:7]}"
    return txt


def construir_lineas_cobranza(
    data: CobranzaPrintData,
    sep_eq: str,
    sep_dash: str,
    template_text: Optional[str] = None,
) -> List[str]:
    """Construye línea a línea el ticket de deudores pendientes (solo quienes deben tickets y/o tapers)."""
    plantilla = template_text if (template_text is not None and str(template_text).strip()) else DEFAULT_COBRANZA_TEMPLATE
    ahora = datetime.now()
    f_emi = data.fecha_emision or ahora.strftime("%Y-%m-%d")
    h_emi = data.hora_emision or ahora.strftime("%H:%M")
    fecha_impresion = formatear_fecha_hora_comanda(f_emi, h_emi)

    activos = [
        it for it in (data.items or [])
        if int(it.get("tickets", 0) or 0) > 0 or int(it.get("tapers", 0) or 0) > 0
    ]

    filas_deudores: List[str] = []
    tot_tk = 0
    tot_tap = 0
    deudor_keys = set()

    for it in activos:
        tk = max(0, int(it.get("tickets", 0) or 0))
        tap = max(0, int(it.get("tapers", 0) or 0))
        tot_tk += tk
        tot_tap += tap
        deudor_keys.add(it.get("policia_id") if it.get("policia_id") is not None else it.get("nombre", ""))

        nombre = normalizar_texto_impresion(str(it.get("nombre") or "POLICIA")).upper() or "POLICIA"
        cod = normalizar_texto_impresion(str(it.get("codigo") or "")).upper()
        f_txt = _formatear_fecha_corta_corto(str(it.get("fecha") or ""))

        partes_qty = []
        if tk > 0:
            partes_qty.append(f"{tk} tk")
        if tap > 0 and (data.mostrar_tapers or tk == 0):
            partes_qty.append(f"{tap} tap")
        qty_str = " + ".join(partes_qty) if partes_qty else "0"

        prefijos = []
        if data.mostrar_fecha_fila and f_txt:
            prefijos.append(f"[{f_txt}]")
        if data.mostrar_codigo and cod and cod != "-":
            prefijos.append(cod)
        pref_str = f"{' '.join(prefijos)} " if prefijos else ""
        filas_deudores.append(f"- {pref_str}{nombre}: {qty_str}")

    if not filas_deudores:
        filas_deudores = ["  (Sin deudores pendientes)"]

    reemplazos = {
        "{SEDE}": normalizar_texto_impresion(data.sede or "LA PROVINCIAL RESTAURANTE").upper(),
        "{sede}": normalizar_texto_impresion(data.sede or "LA PROVINCIAL RESTAURANTE").upper(),
        "{FILTRO_FECHA}": normalizar_texto_impresion(data.filtro_fecha_label or "Todas las fechas pendientes"),
        "{filtro_fecha}": normalizar_texto_impresion(data.filtro_fecha_label or "Todas las fechas pendientes"),
        "{FECHA_EMISION}": fecha_impresion,
        "{fecha_emision}": fecha_impresion,
        "{TOTAL_DEUDORES}": str(len(deudor_keys)),
        "{total_deudores}": str(len(deudor_keys)),
        "{TOTAL_TICKETS}": str(tot_tk),
        "{total_tickets}": str(tot_tk),
        "{TOTAL_TAPERS}": str(tot_tap),
        "{total_tapers}": str(tot_tap),
        "{SEPARADOR}": sep_eq,
        "{separador}": sep_eq,
        "{SEPARADOR_GUION}": sep_dash,
        "{separador_guion}": sep_dash,
    }

    resultado: List[str] = []
    for raw_ln in str(plantilla).splitlines():
        if "{LISTA_DEUDORES}" in raw_ln or "{lista_deudores}" in raw_ln:
            resultado.extend(filas_deudores)
            continue
        ln = raw_ln
        for k, v in reemplazos.items():
            if k in ln:
                ln = ln.replace(k, v)
        resultado.append(ln.rstrip())
    return resultado


def _formatear_desde_lineas(
    line_factory: Callable[[str, str], List[str]],
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    config: Optional[ThermalPrinterConfig] = None,
) -> List[str]:
    cfg = config or ThermalPrinterConfig(width_chars=width_chars)
    w = max(32, min(64, int(cfg.width_chars or width_chars or DEFAULT_PRINTER_WIDTH_CHARS)))
    sep_eq = "=" * w
    sep_dash = "-" * w
    raw_lines = line_factory(sep_eq, sep_dash)
    align = (cfg.title_align or DEFAULT_TITLE_ALIGN).upper()

    out: List[str] = []
    first_non_empty_done = False
    for ln in raw_lines:
        if not first_non_empty_done and ln.strip():
            first_non_empty_done = True
            txt = ln.strip()
            if align == "CENTER":
                out.append(txt.center(w))
            elif align == "RIGHT":
                out.append(txt.rjust(w))
            else:
                out.append(txt)
        else:
            out.append(ln)
    return out


def formatear_ticket_texto(
    vale: ValeImpreso,
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    config: Optional[ThermalPrinterConfig] = None,
) -> List[str]:
    """Genera las líneas del ticket respetando plantilla editable y alineación del encabezado."""
    cfg = config or ThermalPrinterConfig(width_chars=width_chars)
    return _formatear_desde_lineas(
        lambda se, sd: construir_lineas_ticket(vale, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        width_chars=width_chars,
        config=cfg,
    )


def formatear_cobranza_texto(
    data: CobranzaPrintData,
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    config: Optional[ThermalPrinterConfig] = None,
) -> List[str]:
    """Genera las líneas del ticket de cobranzas respetando plantilla editable y alineación."""
    cfg = config or ThermalPrinterConfig(width_chars=width_chars, template_text=DEFAULT_COBRANZA_TEMPLATE)
    return _formatear_desde_lineas(
        lambda se, sd: construir_lineas_cobranza(data, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        width_chars=width_chars,
        config=cfg,
    )


def _generar_escpos_desde_lineas(
    line_factory: Callable[[str, str], List[str]],
    config: Optional[ThermalPrinterConfig] = None,
) -> bytes:
    cfg = config or ThermalPrinterConfig()
    w = max(32, min(64, int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS)))
    sep_eq = "=" * w
    sep_dash = "-" * w
    lineas = line_factory(sep_eq, sep_dash)
    align = (cfg.title_align or DEFAULT_TITLE_ALIGN).upper()

    align_cmd = ESC_ALIGN_LEFT
    if align == "CENTER":
        align_cmd = ESC_ALIGN_CENTER
    elif align == "RIGHT":
        align_cmd = b"\x1b\x61\x02"

    chunks: List[bytes] = [ESC_INIT, ESC_CODEPAGE_PC850]
    extra_top = max(0, int(round((float(cfg.margin_top_mm or DEFAULT_MARGIN_TOP_MM) - 3.0) / 3.5)))
    if extra_top > 0:
        chunks.append(b"\n" * extra_top)

    first_non_empty_done = False
    for ln in lineas:
        if not first_non_empty_done and ln.strip():
            first_non_empty_done = True
            chunks.extend([align_cmd, ESC_BOLD_ON, ESC_SIZE_TALL, encode_escpos_text(f"{ln.strip()}\n"), ESC_SIZE_NORMAL, ESC_BOLD_OFF, ESC_ALIGN_LEFT])
        else:
            chunks.append(encode_escpos_text(f"{ln}\n"))

    feed_n = max(1, min(8, int(cfg.feed_lines or 4)))
    chunks.append(b"\n" * feed_n)

    if str(cfg.cut_type or "").upper() == "FULL":
        chunks.append(GS_CUT_FULL)
    else:
        chunks.append(GS_CUT_PARTIAL_FEED)

    return b"".join(chunks)


def generar_escpos_ticket(
    vale: ValeImpreso,
    config: Optional[ThermalPrinterConfig] = None,
) -> bytes:
    """Construye el payload ESC/POS completo (init + plantilla editable + auto-corte) para 1 vale individual."""
    cfg = config or ThermalPrinterConfig()
    return _generar_escpos_desde_lineas(
        lambda se, sd: construir_lineas_ticket(vale, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        config=cfg,
    )


def generar_escpos_cobranza(
    data: CobranzaPrintData,
    config: Optional[ThermalPrinterConfig] = None,
) -> bytes:
    """Construye el payload ESC/POS completo para el reporte de deudores de cobranzas."""
    cfg = config or ThermalPrinterConfig(template_text=DEFAULT_COBRANZA_TEMPLATE)
    return _generar_escpos_desde_lineas(
        lambda se, sd: construir_lineas_cobranza(data, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        config=cfg,
    )


def _es_impresora_virtual_nombre(nombre: str) -> bool:
    low = (nombre or "").lower()
    return any(v in low for v in ("microsoft print to pdf", "pdf", "xps", "onenote", "fax"))


def _es_impresora_termica_nombre(nombre: str, extra: str = "") -> bool:
    low = f"{nombre or ''} {extra or ''}".lower()
    return any(kw in low for kw in THERMAL_PRINTER_KEYWORDS)


def _listar_impresoras_winspool() -> List[dict]:
    """Lista impresoras instaladas mediante winspool.drv (nombre, puerto, controlador, térmica)."""
    resultados: List[dict] = []
    try:
        winspool = ctypes.WinDLL("winspool.drv")
        PRINTER_ENUM_LOCAL = 0x00000002
        PRINTER_ENUM_CONNECTIONS = 0x00000004
        flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS

        default_name = ""
        size_def = wintypes.DWORD(260)
        def_buf = ctypes.create_unicode_buffer(size_def.value)
        if winspool.GetDefaultPrinterW(def_buf, ctypes.byref(size_def)):
            default_name = def_buf.value or ""

        # Intentar PRINTER_INFO_2W para obtener también pPortName y pDriverName
        class PRINTER_INFO_2W(ctypes.Structure):
            _fields_ = [
                ("pServerName", wintypes.LPWSTR),
                ("pPrinterName", wintypes.LPWSTR),
                ("pShareName", wintypes.LPWSTR),
                ("pPortName", wintypes.LPWSTR),
                ("pDriverName", wintypes.LPWSTR),
                ("pComment", wintypes.LPWSTR),
                ("pLocation", wintypes.LPWSTR),
                ("pDevMode", ctypes.c_void_p),
                ("pSepFile", wintypes.LPWSTR),
                ("pPrintProcessor", wintypes.LPWSTR),
                ("pDatatype", wintypes.LPWSTR),
                ("pParameters", wintypes.LPWSTR),
                ("pSecurityDescriptor", ctypes.c_void_p),
                ("Attributes", wintypes.DWORD),
                ("Priority", wintypes.DWORD),
                ("DefaultPriority", wintypes.DWORD),
                ("StartTime", wintypes.DWORD),
                ("UntilTime", wintypes.DWORD),
                ("Status", wintypes.DWORD),
                ("cJobs", wintypes.DWORD),
                ("AveragePPM", wintypes.DWORD),
            ]

        needed = wintypes.DWORD(0)
        returned = wintypes.DWORD(0)
        winspool.EnumPrintersW(flags, None, 2, None, 0, ctypes.byref(needed), ctypes.byref(returned))
        if needed.value > 0:
            buf = ctypes.create_string_buffer(needed.value)
            ok = winspool.EnumPrintersW(flags, None, 2, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned))
            if ok and returned.value > 0:
                arr_type = PRINTER_INFO_2W * returned.value
                arr = ctypes.cast(buf, ctypes.POINTER(arr_type)).contents
                for item in arr:
                    name = (item.pPrinterName or "").strip()
                    if not name:
                        continue
                    driver = (item.pDriverName or "").strip()
                    port = (item.pPortName or "").strip()
                    extra = f"{driver} {port}"
                    resultados.append({
                        "name": name,
                        "driver": driver,
                        "port": port,
                        "is_default": name == default_name,
                        "is_virtual": _es_impresora_virtual_nombre(name),
                        "is_thermal": _es_impresora_termica_nombre(name, extra),
                    })
                return resultados

        class PRINTER_INFO_4W(ctypes.Structure):
            _fields_ = [
                ("pPrinterName", wintypes.LPWSTR),
                ("pServerName", wintypes.LPWSTR),
                ("Attributes", wintypes.DWORD),
            ]

        needed = wintypes.DWORD(0)
        returned = wintypes.DWORD(0)
        winspool.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(returned))
        if needed.value <= 0:
            return resultados

        buf = ctypes.create_string_buffer(needed.value)
        ok = winspool.EnumPrintersW(flags, None, 4, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned))
        if not ok:
            return resultados

        arr_type = PRINTER_INFO_4W * returned.value
        arr = ctypes.cast(buf, ctypes.POINTER(arr_type)).contents
        for item in arr:
            name = (item.pPrinterName or "").strip()
            if name:
                resultados.append({
                    "name": name,
                    "driver": "",
                    "port": "",
                    "is_default": name == default_name,
                    "is_virtual": _es_impresora_virtual_nombre(name),
                    "is_thermal": _es_impresora_termica_nombre(name),
                })
    except Exception:
        pass
    return resultados


def listar_impresoras() -> List[dict]:
    """Devuelve todas las impresoras instaladas en Windows indicando térmica, física y predeterminada."""
    encontradas: List[dict] = []
    por_nombre = {}

    # Primero consultar WinSpool para capturar nombre, puerto y controlador reales en <30ms
    for winfo in _listar_impresoras_winspool():
        name = winfo["name"]
        if name not in por_nombre:
            por_nombre[name] = winfo
            encontradas.append(winfo)

    # Completar con QtPrintSupport únicamente si WinSpool no devolvió impresoras
    if not encontradas:
        try:
            from PySide6.QtPrintSupport import QPrinterInfo
            default_qt = QPrinterInfo.defaultPrinterName()
            for info in QPrinterInfo.availablePrinters():
                name = (info.printerName() or "").strip()
                if not name:
                    continue
                extra = f"{info.makeAndModel() or ''} {info.description() or ''}"
                is_def = (name == default_qt) or info.isDefault()
                is_term = _es_impresora_termica_nombre(name, extra)
                if name in por_nombre:
                    por_nombre[name]["is_default"] = por_nombre[name]["is_default"] or is_def
                    por_nombre[name]["is_thermal"] = por_nombre[name]["is_thermal"] or is_term
                else:
                    item = {
                        "name": name,
                        "driver": info.makeAndModel() or "",
                        "port": "",
                        "is_default": is_def,
                        "is_virtual": _es_impresora_virtual_nombre(name),
                        "is_thermal": is_term,
                    }
                    por_nombre[name] = item
                    encontradas.append(item)
        except Exception:
            pass

    # Priorizar: 1) Térmicas, 2) Físicas instaladas, 3) Predeterminada, 4) Alfabético
    encontradas.sort(
        key=lambda x: (
            not x.get("is_thermal", False),
            x.get("is_virtual", False),
            not x.get("is_default", False),
            x["name"].lower(),
        )
    )
    return encontradas


def resolver_impresora_objetivo(preferida: str = "") -> Tuple[Optional[str], bool, str]:
    """
    Resuelve el nombre de impresora a usar.
    Retorna: (nombre_impresora, es_termica_detectada, descripcion_estado)
    """
    impresoras = listar_impresoras()
    pref = (preferida or "").strip()

    if pref and pref.upper() != "AUTO":
        for p in impresoras:
            if p["name"].lower() == pref.lower():
                return p["name"], p["is_thermal"], f"Configurada: {p['name']}"
        # Permitir nombre manual (por si aún se instalará con ese nombre exacto)
        return pref, _es_impresora_termica_nombre(pref), f"Configurada (esperando conexión): {pref}"

    termicas = [p for p in impresoras if p["is_thermal"]]
    if termicas:
        # Preferir Xprinter / POS-80 si hay varias
        for p in termicas:
            if any(k in p["name"].lower() for k in ("xprinter", "xp-", "pos-80", "pos80")):
                return p["name"], True, f"Detectada térmica: {p['name']}"
        return termicas[0]["name"], True, f"Detectada térmica: {termicas[0]['name']}"

    no_virtuales = [
        p for p in impresoras
        if not any(v in p["name"].lower() for v in ("pdf", "xps", "onenote", "fax"))
    ]
    if no_virtuales:
        elegida = next((p for p in no_virtuales if p["is_default"]), no_virtuales[0])
        return elegida["name"], False, f"Predeterminada: {elegida['name']} (conecta Xprinter 80mm para autocorte)"

    if impresoras:
        elegida = next((p for p in impresoras if p["is_default"]), impresoras[0])
        return elegida["name"], False, f"Solo impresora virtual disponible ({elegida['name']}); Xprinter 80mm lista al conectar USB"

    return None, False, "Sin impresora conectada en esta PC (perfil Xprinter 80mm / POS-80 preconfigurado)"


class _DOC_INFO_1W(ctypes.Structure):
    _fields_ = [
        ("pDocName", wintypes.LPWSTR),
        ("pOutputFile", wintypes.LPWSTR),
        ("pDatatype", wintypes.LPWSTR),
    ]


def enviar_raw_windows(printer_name: str, payload: bytes, doc_name: str) -> Tuple[bool, str]:
    """Envía bytes ESC/POS RAW a la cola de Windows como un trabajo independiente (StartDocPrinterW)."""
    if not printer_name:
        return False, "No se especificó el nombre de la impresora."

    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    hPrinter = wintypes.HANDLE()

    if not winspool.OpenPrinterW(printer_name, ctypes.byref(hPrinter), None):
        err = ctypes.get_last_error()
        return False, f"No se pudo abrir la impresora '{printer_name}' (código Win32: {err})."

    try:
        doc_info = _DOC_INFO_1W(
            pDocName=doc_name,
            pOutputFile=None,
            pDatatype="RAW",
        )
        job_id = winspool.StartDocPrinterW(hPrinter, 1, ctypes.byref(doc_info))
        if job_id <= 0:
            err = ctypes.get_last_error()
            return False, f"No se pudo iniciar documento RAW en '{printer_name}' (código Win32: {err})."

        try:
            if not winspool.StartPagePrinter(hPrinter):
                err = ctypes.get_last_error()
                return False, f"Error StartPagePrinter en '{printer_name}' (código Win32: {err})."
            try:
                written = wintypes.DWORD(0)
                buf = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
                ok = winspool.WritePrinter(hPrinter, buf, len(payload), ctypes.byref(written))
                if not ok or written.value != len(payload):
                    err = ctypes.get_last_error()
                    return False, f"Escritura incompleta a '{printer_name}' ({written.value}/{len(payload)} bytes, err={err})."
            finally:
                winspool.EndPagePrinter(hPrinter)
        finally:
            winspool.EndDocPrinter(hPrinter)

        return True, f"Enviado a {printer_name}"
    finally:
        winspool.ClosePrinter(hPrinter)


def _es_impresora_solo_texto(nombre: str, driver: str = "") -> bool:
    low = f"{nombre or ''} {driver or ''}".lower()
    return "generic / text" in low


def _build_ticket_qfont(cfg: ThermalPrinterConfig, for_printer: bool = False):
    from PySide6.QtGui import QFont

    family = (cfg.font_family or DEFAULT_FONT_FAMILY).strip() or DEFAULT_FONT_FAMILY
    size = max(7, min(18, int(cfg.font_size or DEFAULT_FONT_SIZE)))
    font = QFont(family, size)
    font.setBold(bool(cfg.font_bold))
    if for_printer:
        # En cabezal térmico 203 DPI evita suavizado grisáceo y dispara tinta 100% negra sólida
        font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    return font


def _wrap_text_lines(text: str, fm, max_width: float) -> List[str]:
    """Divide texto en múltiples líneas si excede el ancho útil sin cortar palabras bruscamente."""
    if not text or fm.horizontalAdvance(text) <= max_width:
        return [text]
    words = text.split(" ")
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if fm.horizontalAdvance(cand) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [text]


def _renderizar_lineas_en_painter(
    painter,
    printable_width_px: float,
    line_factory: Callable[[str, str], List[str]],
    config: Optional[ThermalPrinterConfig] = None,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    for_printer: bool = False,
) -> float:
    """
    Motor común de dibujo en negro sólido 1:1 entre Vista Previa e Impresora 80mm.
    """
    import re
    from PySide6.QtCore import Qt, QRectF
    from PySide6.QtGui import QColor, QPainter

    cfg = config or ThermalPrinterConfig()
    w = max(80.0, float(printable_width_px))

    font = _build_ticket_qfont(cfg, for_printer=for_printer)
    painter.save()
    try:
        if for_printer:
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, False)
        painter.setPen(QColor(0, 0, 0))
        painter.setFont(font)
        fm = painter.fontMetrics()

        line_h = max(12.0, float(fm.height()) * 1.18)

        eq_w = max(1.0, float(fm.horizontalAdvance("=")))
        dash_w = max(1.0, float(fm.horizontalAdvance("-")))
        sep_eq = "=" * max(12, int(w / eq_w))
        sep_dash = "-" * max(12, int(w / dash_w))

        lineas = line_factory(sep_eq, sep_dash)

        align_mode = (cfg.title_align or DEFAULT_TITLE_ALIGN).upper()
        title_flag = Qt.AlignmentFlag.AlignLeft
        if align_mode == "CENTER":
            title_flag = Qt.AlignmentFlag.AlignHCenter
        elif align_mode == "RIGHT":
            title_flag = Qt.AlignmentFlag.AlignRight

        y = float(origin_y)
        first_non_empty_done = False
        pending_col_indent = 0.0

        for ln in lineas:
            if ln == "":
                y += line_h * 0.72
                pending_col_indent = 0.0
                continue

            if not first_non_empty_done:
                first_non_empty_done = True
                painter.drawText(
                    QRectF(origin_x, y, w, line_h),
                    title_flag | Qt.AlignmentFlag.AlignVCenter,
                    ln.strip(),
                )
                y += line_h
                pending_col_indent = 0.0
                continue

            # Mantener alineación vertical perfecta bajo '1   VALE POLICIAL :' en fuentes proporcionales
            m_lead = re.match(r"^(\d+\s{2,})(.+)$", ln)
            if m_lead:
                prefix_txt, body_txt = m_lead.group(1), m_lead.group(2)
                pending_col_indent = float(fm.horizontalAdvance(prefix_txt))
                body_x = origin_x + pending_col_indent
                body_w = max(40.0, w - pending_col_indent)
                painter.drawText(
                    QRectF(origin_x, y, pending_col_indent, line_h),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    prefix_txt.strip(),
                )
                for sub_ln in _wrap_text_lines(body_txt, fm, body_w):
                    painter.drawText(
                        QRectF(body_x, y, body_w, line_h),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        sub_ln,
                    )
                    y += line_h
                continue

            if pending_col_indent > 0.0 and ln.startswith("  "):
                body_x = origin_x + pending_col_indent
                body_w = max(40.0, w - pending_col_indent)
                for sub_ln in _wrap_text_lines(ln.lstrip(), fm, body_w):
                    painter.drawText(
                        QRectF(body_x, y, body_w, line_h),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        sub_ln,
                    )
                    y += line_h
                continue

            pending_col_indent = 0.0
            for sub_ln in _wrap_text_lines(ln, fm, w):
                painter.drawText(
                    QRectF(origin_x, y, w, line_h),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    sub_ln,
                )
                y += line_h

        return y - float(origin_y)
    finally:
        painter.restore()


def renderizar_ticket_en_painter(
    painter,
    printable_width_px: float,
    vale: ValeImpreso,
    config: Optional[ThermalPrinterConfig] = None,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    for_printer: bool = False,
) -> float:
    """Renderiza un vale policial editable en negro sólido y fiel 1:1 entre Vista Previa e Impresora 80mm."""
    cfg = config or ThermalPrinterConfig()
    return _renderizar_lineas_en_painter(
        painter,
        printable_width_px=printable_width_px,
        line_factory=lambda se, sd: construir_lineas_ticket(vale, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        config=cfg,
        origin_x=origin_x,
        origin_y=origin_y,
        for_printer=for_printer,
    )


def renderizar_cobranza_en_painter(
    painter,
    printable_width_px: float,
    data: CobranzaPrintData,
    config: Optional[ThermalPrinterConfig] = None,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    for_printer: bool = False,
) -> float:
    """Renderiza la lista de deudores de cobranzas en negro sólido y fiel 1:1 entre Vista Previa e Impresora 80mm."""
    cfg = config or ThermalPrinterConfig(template_text=DEFAULT_COBRANZA_TEMPLATE)
    return _renderizar_lineas_en_painter(
        painter,
        printable_width_px=printable_width_px,
        line_factory=lambda se, sd: construir_lineas_cobranza(data, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        config=cfg,
        origin_x=origin_x,
        origin_y=origin_y,
        for_printer=for_printer,
    )


def _medir_altura_lineas_px(
    printable_width_px: float,
    line_factory: Callable[[str, str], List[str]],
    config: Optional[ThermalPrinterConfig] = None,
    dpi_ref: int = 96,
) -> float:
    from PySide6.QtGui import QImage, QPainter

    img = QImage(16, 16, QImage.Format.Format_ARGB32)
    img.setDotsPerMeterX(int(dpi_ref / 0.0254))
    img.setDotsPerMeterY(int(dpi_ref / 0.0254))
    painter = QPainter(img)
    try:
        return _renderizar_lineas_en_painter(
            painter,
            printable_width_px=printable_width_px,
            line_factory=line_factory,
            config=config,
            origin_x=0.0,
            origin_y=0.0,
            for_printer=False,
        )
    finally:
        painter.end()


def medir_altura_ticket_px(
    printable_width_px: float,
    vale: ValeImpreso,
    config: Optional[ThermalPrinterConfig] = None,
    dpi_ref: int = 96,
) -> float:
    """Calcula el alto requerido del ticket sin dibujar sobre impresora."""
    cfg = config or ThermalPrinterConfig()
    return _medir_altura_lineas_px(
        printable_width_px,
        line_factory=lambda se, sd: construir_lineas_ticket(vale, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        config=cfg,
        dpi_ref=dpi_ref,
    )


def medir_altura_cobranza_px(
    printable_width_px: float,
    data: CobranzaPrintData,
    config: Optional[ThermalPrinterConfig] = None,
    dpi_ref: int = 96,
) -> float:
    """Calcula el alto requerido del reporte de cobranzas sin dibujar sobre impresora."""
    cfg = config or ThermalPrinterConfig(template_text=DEFAULT_COBRANZA_TEMPLATE)
    return _medir_altura_lineas_px(
        printable_width_px,
        line_factory=lambda se, sd: construir_lineas_cobranza(data, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        config=cfg,
        dpi_ref=dpi_ref,
    )


def _imprimir_lineas_gdi_windows(
    printer_name: str,
    doc_title: str,
    line_factory: Callable[[str, str], List[str]],
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    paper_width_mm: float = DEFAULT_PAPER_WIDTH_MM,
    config: Optional[ThermalPrinterConfig] = None,
) -> Tuple[bool, str]:
    try:
        from PySide6.QtCore import QSizeF, QMarginsF
        from PySide6.QtGui import QPainter, QPageLayout, QPageSize
        from PySide6.QtPrintSupport import QPrinter
    except Exception as exc:
        return False, f"PySide6 QtPrintSupport no disponible: {exc}"

    cfg = config or ThermalPrinterConfig(width_chars=width_chars, paper_width_mm=paper_width_mm)
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setPrinterName(printer_name)
    if not printer.isValid():
        return False, f"La impresora '{printer_name}' no es válida o no está disponible."

    printer.setDocName(doc_title)

    w_mm = float(cfg.paper_width_mm or paper_width_mm or 80.0)
    margin_lr_mm = 4.0
    margin_top_mm = max(0.0, float(cfg.margin_top_mm if cfg.margin_top_mm is not None else DEFAULT_MARGIN_TOP_MM))
    margin_bot_mm = DEFAULT_MARGIN_BOTTOM_MM
    printable_mm = max(50.0, w_mm - (margin_lr_mm * 2.0))

    dpi_y = max(96, int(printer.logicalDpiY() or 203))
    dpi_x = max(96, int(printer.logicalDpiX() or 203))
    printable_px_est = (printable_mm / 25.4) * dpi_x
    content_h_px = _medir_altura_lineas_px(printable_px_est, line_factory=line_factory, config=cfg, dpi_ref=dpi_y)
    page_h_mm = max(42.0, (content_h_px / dpi_y) * 25.4 + margin_top_mm + margin_bot_mm + 2.0)

    page_size = QPageSize(QSizeF(w_mm, page_h_mm), QPageSize.Unit.Millimeter, "Ticket80mm")
    printer.setPageSize(page_size)
    printer.setPageMargins(
        QMarginsF(margin_lr_mm, margin_top_mm, margin_lr_mm, margin_bot_mm),
        QPageLayout.Unit.Millimeter,
    )

    painter = QPainter()
    if not painter.begin(printer):
        return False, f"No se pudo iniciar la impresión GDI en '{printer_name}'."

    try:
        paint_rect = printer.pageLayout().paintRectPixels(dpi_x)
        printable_w = float(paint_rect.width() or printable_px_est)
        _renderizar_lineas_en_painter(
            painter,
            printable_width_px=printable_w,
            line_factory=line_factory,
            config=cfg,
            origin_x=0.0,
            origin_y=0.0,
            for_printer=True,
        )
    finally:
        painter.end()

    return True, f"Impreso en negro sólido vía Windows ({printer_name})"


def imprimir_ticket_gdi_windows(
    printer_name: str,
    vale: ValeImpreso,
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    paper_width_mm: float = DEFAULT_PAPER_WIDTH_MM,
    config: Optional[ThermalPrinterConfig] = None,
) -> Tuple[bool, str]:
    """
    Envía 1 vale como trabajo individual en negro sólido mediante Driver Windows (QPrinter 80mm).
    Usa exactamente la fuente, tamaño y negrita configurados y separa cada vale para autocorte.
    """
    cfg = config or ThermalPrinterConfig(width_chars=width_chars, paper_width_mm=paper_width_mm)
    return _imprimir_lineas_gdi_windows(
        printer_name=printer_name,
        doc_title=f"La Provincial - {vale.codigo}",
        line_factory=lambda se, sd: construir_lineas_ticket(vale, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        width_chars=width_chars,
        paper_width_mm=paper_width_mm,
        config=cfg,
    )


def imprimir_cobranza_gdi_windows(
    printer_name: str,
    data: CobranzaPrintData,
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    paper_width_mm: float = DEFAULT_PAPER_WIDTH_MM,
    config: Optional[ThermalPrinterConfig] = None,
) -> Tuple[bool, str]:
    """Envía el reporte de deudores de cobranzas 80mm en negro sólido vía Driver Windows."""
    cfg = config or ThermalPrinterConfig(width_chars=width_chars, paper_width_mm=paper_width_mm, template_text=DEFAULT_COBRANZA_TEMPLATE)
    return _imprimir_lineas_gdi_windows(
        printer_name=printer_name,
        doc_title="La Provincial - Cobranzas Pendientes",
        line_factory=lambda se, sd: construir_lineas_cobranza(data, sep_eq=se, sep_dash=sd, template_text=cfg.template_text),
        width_chars=width_chars,
        paper_width_mm=paper_width_mm,
        config=cfg,
    )


class ThermalPrinterService:
    """
    Servicio preconfigurado para impresora térmica 80mm (Xprinter / POS-80).
    Imprime lotes de vales enviando cada vale como un trabajo separado con fuente/tamaño/negrita reales.
    """

    def __init__(
        self,
        raw_sender: Optional[Callable[[str, bytes, str], Tuple[bool, str]]] = None,
        gdi_sender: Optional[Callable[[str, ValeImpreso, int, float], Tuple[bool, str]]] = None,
    ):
        self._has_custom_raw_sender = raw_sender is not None
        self._has_custom_gdi_sender = gdi_sender is not None
        self._raw_sender = raw_sender or enviar_raw_windows
        self._gdi_sender = gdi_sender or imprimir_ticket_gdi_windows

    @staticmethod
    def listar_impresoras() -> List[dict]:
        return listar_impresoras()

    @staticmethod
    def resolver_impresora(preferida: str = "AUTO") -> Tuple[Optional[str], bool, str]:
        return resolver_impresora_objetivo(preferida)

    @staticmethod
    def preview_texto(vale: ValeImpreso, width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS, config: Optional[ThermalPrinterConfig] = None) -> str:
        return "\n".join(formatear_ticket_texto(vale, width_chars=width_chars, config=config))

    @staticmethod
    def preview_cobranza_texto(data: CobranzaPrintData, width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS, config: Optional[ThermalPrinterConfig] = None) -> str:
        return "\n".join(formatear_cobranza_texto(data, width_chars=width_chars, config=config))

    @staticmethod
    def build_escpos_payload(vale: ValeImpreso, config: Optional[ThermalPrinterConfig] = None) -> bytes:
        return generar_escpos_ticket(vale, config=config)

    @staticmethod
    def build_escpos_cobranza_payload(data: CobranzaPrintData, config: Optional[ThermalPrinterConfig] = None) -> bytes:
        return generar_escpos_cobranza(data, config=config)

    def imprimir_cobranza(
        self,
        data: CobranzaPrintData,
        config: Optional[ThermalPrinterConfig] = None,
    ) -> Tuple[bool, str]:
        """Imprime el ticket de cobranzas pendientes (solo deudores actuales) con auto-corte."""
        activos = [
            it for it in (data.items or [])
            if int(it.get("tickets", 0) or 0) > 0 or int(it.get("tapers", 0) or 0) > 0
        ]
        if not activos:
            return False, "No hay deudores pendientes para imprimir con el filtro actual."

        cfg = config or ThermalPrinterConfig(template_text=DEFAULT_COBRANZA_TEMPLATE)
        printer_name, _, _ = resolver_impresora_objetivo(cfg.printer_name)
        if not printer_name:
            return (
                False,
                "No se detectó ninguna impresora conectada en Windows. Conecta la Xprinter 80mm por USB o selecciona una impresora.",
            )

        data_clean = CobranzaPrintData(
            sede=data.sede,
            filtro_fecha_label=data.filtro_fecha_label,
            fecha_emision=data.fecha_emision,
            hora_emision=data.hora_emision,
            items=activos,
            mostrar_fecha_fila=data.mostrar_fecha_fila,
            mostrar_tapers=data.mostrar_tapers,
            mostrar_codigo=data.mostrar_codigo,
        )
        doc_title = "La Provincial - Cobranzas Pendientes"
        usar_gdi_auto = (
            (cfg.driver_mode == DRIVER_WINDOWS_GDI and not self._has_custom_raw_sender)
            or _es_impresora_virtual_nombre(printer_name)
        )

        if usar_gdi_auto:
            ok, msg = imprimir_cobranza_gdi_windows(
                printer_name,
                data_clean,
                width_chars=int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS),
                paper_width_mm=float(cfg.paper_width_mm or DEFAULT_PAPER_WIDTH_MM),
                config=cfg,
            )
        else:
            payload = self.build_escpos_cobranza_payload(data_clean, cfg)
            ok, msg = self._raw_sender(printer_name, payload, doc_title)
            if not ok and any(k in msg.lower() for k in ("1804", "3003", "datatype")):
                ok, msg = imprimir_cobranza_gdi_windows(
                    printer_name,
                    data_clean,
                    width_chars=int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS),
                    paper_width_mm=float(cfg.paper_width_mm or DEFAULT_PAPER_WIDTH_MM),
                    config=cfg,
                )

        if not ok:
            return False, f"Error al imprimir reporte de cobranzas: {msg}"
        return True, f"Reporte de cobranzas ({len(activos)} registro(s) pendientes) enviado a '{printer_name}'."

    def _enviar_gdi(self, printer_name: str, vale: ValeImpreso, cfg: ThermalPrinterConfig) -> Tuple[bool, str]:
        if self._has_custom_gdi_sender:
            return self._gdi_sender(
                printer_name,
                vale,
                int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS),
                float(cfg.paper_width_mm or DEFAULT_PAPER_WIDTH_MM),
            )
        return imprimir_ticket_gdi_windows(
            printer_name,
            vale,
            width_chars=int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS),
            paper_width_mm=float(cfg.paper_width_mm or DEFAULT_PAPER_WIDTH_MM),
            config=cfg,
        )

    def imprimir_lote(
        self,
        vales: List[ValeImpreso],
        config: Optional[ThermalPrinterConfig] = None,
    ) -> Tuple[bool, int, str]:
        """
        Imprime una lista de vales como trabajos individuales con corte automático entre cada uno.
        Retorna: (todo_ok, cantidad_trabajos_enviados, mensaje_resumen)
        """
        if not vales:
            return False, 0, "No hay vales en la cola para imprimir."

        cfg = config or ThermalPrinterConfig()
        printer_name, _, _ = resolver_impresora_objetivo(cfg.printer_name)
        if not printer_name:
            return (
                False,
                0,
                "No se detectó ninguna impresora conectada en Windows. Conecta la Xprinter 80mm por USB o selecciona una impresora.",
            )

        copias = max(1, min(5, int(cfg.copias_por_vale or 1)))
        enviados = 0
        usar_gdi_auto = (
            (cfg.driver_mode == DRIVER_WINDOWS_GDI and not self._has_custom_raw_sender)
            or _es_impresora_virtual_nombre(printer_name)
        )

        for v in vales:
            for copia_idx in range(copias):
                sufijo = f" (c{copia_idx + 1})" if copias > 1 else ""
                doc_title = f"La Provincial - Vale {v.codigo}{sufijo}"

                if usar_gdi_auto:
                    ok, msg = self._enviar_gdi(printer_name, v, cfg)
                else:
                    payload = self.build_escpos_payload(v, cfg)
                    ok, msg = self._raw_sender(printer_name, payload, doc_title)
                    if not ok and enviados == 0 and any(k in msg.lower() for k in ("1804", "3003", "datatype")):
                        usar_gdi_auto = True
                        ok, msg = self._enviar_gdi(printer_name, v, cfg)

                if not ok:
                    return (
                        False,
                        enviados,
                        f"Se imprimieron {enviados} vale(s) antes del error en {v.codigo}: {msg}",
                    )
                enviados += 1

        return (
            True,
            enviados,
            f"Se enviaron {enviados} ticket(s) individuales con auto-corte a '{printer_name}'.",
        )
