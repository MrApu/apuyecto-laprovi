import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional, Tuple, Any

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


def formatear_ticket_texto(
    vale: ValeImpreso,
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
) -> List[str]:
    """Genera las líneas exactas del ticket siguiendo el formato físico COMANDA."""
    w = max(32, min(64, int(width_chars or DEFAULT_PRINTER_WIDTH_CHARS)))
    sep_eq = "=" * w
    fecha_hora = formatear_fecha_hora_comanda(vale.fecha_emision, vale.hora_emision)
    valido_hasta = formatear_fecha_validez_corta(vale.fecha_valido_hasta)
    policia_txt = normalizar_texto_impresion(vale.apellidos_impresos).upper()
    atiende_txt = normalizar_texto_impresion(vale.atiende or "CAJA 1").upper()
    codigo_txt = normalizar_texto_impresion(vale.codigo).upper()

    lineas = [
        "COMANDA".center(w),
        "",
        f"Codigo: {codigo_txt}",
        f"Policia: {policia_txt}",
        f"Atiende: {atiende_txt}",
        f"Fecha: {fecha_hora}",
        sep_eq,
        "",
        "1   VALE POLICIAL :",
        "    VALIDO HASTA EL",
        f"    {valido_hasta}",
        "",
        sep_eq,
    ]
    return lineas


def generar_escpos_ticket(
    vale: ValeImpreso,
    config: Optional[ThermalPrinterConfig] = None,
) -> bytes:
    """Construye el payload ESC/POS completo (init + formato + auto-corte) para 1 vale individual."""
    cfg = config or ThermalPrinterConfig()
    w = max(32, min(64, int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS)))
    sep_eq = "=" * w
    fecha_hora = formatear_fecha_hora_comanda(vale.fecha_emision, vale.hora_emision)
    valido_hasta = formatear_fecha_validez_corta(vale.fecha_valido_hasta)
    policia_txt = normalizar_texto_impresion(vale.apellidos_impresos).upper()
    atiende_txt = normalizar_texto_impresion(vale.atiende or "CAJA 1").upper()
    codigo_txt = normalizar_texto_impresion(vale.codigo).upper()

    chunks: List[bytes] = [
        ESC_INIT,
        ESC_CODEPAGE_PC850,
        # Encabezado centrado
        ESC_ALIGN_CENTER,
        ESC_BOLD_ON,
        ESC_SIZE_TALL,
        encode_escpos_text("COMANDA\n"),
        ESC_SIZE_NORMAL,
        ESC_BOLD_OFF,
        ESC_ALIGN_LEFT,
        b"\n",
        # Datos del vale
        ESC_BOLD_ON,
        encode_escpos_text(f"Codigo: {codigo_txt}\n"),
        encode_escpos_text(f"Policia: {policia_txt}\n"),
        ESC_BOLD_OFF,
        encode_escpos_text(f"Atiende: {atiende_txt}\n"),
        encode_escpos_text(f"Fecha: {fecha_hora}\n"),
        encode_escpos_text(f"{sep_eq}\n"),
        b"\n",
        # Cuerpo principal del vale
        ESC_BOLD_ON,
        encode_escpos_text("1   VALE POLICIAL :\n"),
        ESC_BOLD_OFF,
        encode_escpos_text("    VALIDO HASTA EL\n"),
        ESC_BOLD_ON,
        encode_escpos_text(f"    {valido_hasta}\n"),
        ESC_BOLD_OFF,
        b"\n",
        encode_escpos_text(f"{sep_eq}\n"),
    ]

    feed_n = max(1, min(8, int(cfg.feed_lines or 4)))
    chunks.append(b"\n" * feed_n)

    if str(cfg.cut_type or "").upper() == "FULL":
        chunks.append(GS_CUT_FULL)
    else:
        chunks.append(GS_CUT_PARTIAL_FEED)

    return b"".join(chunks)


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

    # Primero consultar WinSpool para capturar nombre, puerto y controlador reales
    for winfo in _listar_impresoras_winspool():
        name = winfo["name"]
        if name not in por_nombre:
            por_nombre[name] = winfo
            encontradas.append(winfo)

    # Completar con QtPrintSupport (makeAndModel / description)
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


def imprimir_ticket_gdi_windows(
    printer_name: str,
    vale: ValeImpreso,
    width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS,
    paper_width_mm: float = DEFAULT_PAPER_WIDTH_MM,
) -> Tuple[bool, str]:
    """
    Envía 1 vale como un trabajo individual mediante el Driver Windows (QPrinter 80mm).
    Al crear un QPrinter por vale, incluso los drivers sin RAW cortan cada ticket por separado.
    """
    try:
        from PySide6.QtCore import QSizeF, QMarginsF
        from PySide6.QtGui import QFont, QPainter, QPageLayout, QPageSize
        from PySide6.QtPrintSupport import QPrinter
    except Exception as exc:
        return False, f"PySide6 QtPrintSupport no disponible: {exc}"

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setPrinterName(printer_name)
    if not printer.isValid():
        return False, f"La impresora '{printer_name}' no es válida o no está disponible."

    printer.setDocName(f"La Provincial - {vale.codigo}")
    # Papel continuo térmico de 80mm (ancho útil ~76mm, alto compacto por ticket)
    page_size = QPageSize(QSizeF(float(paper_width_mm or 80.0), 75.0), QPageSize.Unit.Millimeter, "Ticket80mm")
    printer.setPageSize(page_size)
    printer.setPageMargins(QMarginsF(2.0, 2.0, 2.0, 2.0), QPageLayout.Unit.Millimeter)

    lineas = formatear_ticket_texto(vale, width_chars=width_chars)
    painter = QPainter()
    if not painter.begin(printer):
        return False, f"No se pudo iniciar la impresión GDI en '{printer_name}'."

    try:
        font = QFont("Consolas", 9)
        font.setStyleHint(QFont.StyleHint.TypeWriter)
        painter.setFont(font)
        fm = painter.fontMetrics()
        line_h = int(fm.height() * 1.25)
        y = line_h
        for ln in lineas:
            painter.drawText(10, y, ln)
            y += line_h
    finally:
        painter.end()

    return True, f"Impreso vía Driver Windows ({printer_name})"


class ThermalPrinterService:
    """
    Servicio preconfigurado para impresora térmica 80mm (Xprinter / POS-80).
    Imprime lotes de vales enviando cada vale como un documento separado con comando de auto-corte,
    evitando que queden pegados en una sola tira o tener que imprimir 1 por 1.
    """

    def __init__(
        self,
        raw_sender: Optional[Callable[[str, bytes, str], Tuple[bool, str]]] = None,
        gdi_sender: Optional[Callable[[str, ValeImpreso, int, float], Tuple[bool, str]]] = None,
    ):
        self._raw_sender = raw_sender or enviar_raw_windows
        self._gdi_sender = gdi_sender or imprimir_ticket_gdi_windows

    @staticmethod
    def listar_impresoras() -> List[dict]:
        return listar_impresoras()

    @staticmethod
    def resolver_impresora(preferida: str = "AUTO") -> Tuple[Optional[str], bool, str]:
        return resolver_impresora_objetivo(preferida)

    @staticmethod
    def preview_texto(vale: ValeImpreso, width_chars: int = DEFAULT_PRINTER_WIDTH_CHARS) -> str:
        return "\n".join(formatear_ticket_texto(vale, width_chars=width_chars))

    @staticmethod
    def build_escpos_payload(vale: ValeImpreso, config: Optional[ThermalPrinterConfig] = None) -> bytes:
        return generar_escpos_ticket(vale, config=config)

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
        # Por defecto: ESC/POS RAW con autocorte automático para impresoras térmicas/físicas;
        # Driver GDI (1 trabajo por vale) automáticamente si la cola seleccionada es virtual (PDF/XPS/OneNote/Fax).
        usar_gdi_auto = (cfg.driver_mode == DRIVER_WINDOWS_GDI) or _es_impresora_virtual_nombre(printer_name)

        for v in vales:
            for copia_idx in range(copias):
                sufijo = f" (c{copia_idx + 1})" if copias > 1 else ""
                doc_title = f"La Provincial - Vale {v.codigo}{sufijo}"

                if usar_gdi_auto:
                    ok, msg = self._gdi_sender(
                        printer_name,
                        v,
                        int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS),
                        float(cfg.paper_width_mm or DEFAULT_PAPER_WIDTH_MM),
                    )
                else:
                    payload = self.build_escpos_payload(v, cfg)
                    ok, msg = self._raw_sender(printer_name, payload, doc_title)
                    # Si el driver de Windows rechaza datatype RAW (ej. driver v4/XPS: Win32 1804/3003), reintentar vía GDI 1 trabajo por vale
                    if not ok and enviados == 0 and any(k in msg.lower() for k in ("1804", "3003", "datatype")):
                        usar_gdi_auto = True
                        ok, msg = self._gdi_sender(
                            printer_name,
                            v,
                            int(cfg.width_chars or DEFAULT_PRINTER_WIDTH_CHARS),
                            float(cfg.paper_width_mm or DEFAULT_PAPER_WIDTH_MM),
                        )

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
