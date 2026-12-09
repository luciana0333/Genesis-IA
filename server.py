import json
import os
import sys
from email.parser import BytesParser
from email.policy import default
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from app.analizadores.analizador_diccionario_procedimientos import diccionario_por_procedimiento, verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import diccionario_por_tabla, verificar_diccionario_tablas
from app.analizadores.analizador_tablas import verificar_tabla
from app.analizadores.analizador_esquemas import tiene_esquema, verificar_esquema
from app.analizadores.analizador_funciones import es_funcion, verificar_funcion
from app.analizadores.analizador_scripts import verificar_script
from app.analizadores.analizador_indices import verificar_indices
from app.analizadores.analizador_reportes import verificar_reporte
from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.deteccion_objeto import detectar_objeto
from app.analizadores.diccionario_generador import diccionario_faltante_procedimiento, diccionario_faltante_tabla
from app.analizadores.diccionario_varios import unir_faltantes
from app.analizadores.planes_ejecucion.servicio import analizar_plan_completo
from app.analizadores import ortografia
from app.analizadores.siglas import aprobar_sigla, significado as significado_sigla
from app.analizadores.planes_ejecucion.lote import MAXIMO_POR_ARCHIVO, MAXIMO_POR_ARCHIVO_MB, analizar_lote
from app.analizadores.saltos_linea import normalizar_saltos
from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura
from app.analizadores.validador_en_modulos import validar_para_modulo
from app.bitbucket.cliente import ClienteBitbucket, ErrorBitbucket
from app.bitbucket.credencial import COMANDO_GUARDAR, SinCredencial, leer_credencial
from app.bitbucket.enlace import EnlaceInvalido, leer_enlace
from app.bitbucket.servicio import leer_cambio


# Compilación de producción del frontend React (cd frontend && npm run build).
DIRECTORIO_FRONTEND = Path(__file__).resolve().parent / 'frontend' / 'dist'


def _campo_formulario(formulario, nombre: str):
    """Texto de un campo simple del formulario multipart (o None si no viene)."""
    parte = next(
        (p for p in formulario.iter_parts() if p.get_param('name', header='content-disposition') == nombre),
        None,
    )
    return parte.get_content().strip() if parte is not None else None


def _area_y_limite(formulario):
    """Área elegida en la pantalla (reporte | negocio) y su límite de tiempo en segundos."""
    area = _campo_formulario(formulario, 'area') or 'negocio'
    try:
        limite = float(_campo_formulario(formulario, 'limite'))
    except (TypeError, ValueError):
        limite = None
    return area, limite


def _serializar_hallazgo(hallazgo):
    """Un hallazgo como lo espera la pantalla (mismo formato en buenas prácticas y en el validador)."""
    severidad = str(hallazgo.severidad.value).lower()
    return {
        'linea': hallazgo.linea,
        'origen': hallazgo.origen.value,
        'severidad': severidad,
        'regla': hallazgo.regla,
        'mensaje': hallazgo.mensaje,
        # Dónde empieza el «Qué hacer» cuando lo que se encontró tiene varias oraciones (si no, la
        # pantalla corta en la primera oración, como siempre).
        'inicioQueHacer': getattr(hallazgo, 'inicio_que_hacer', None),
        # En qué cajita está la línea (p. ej. 'indices'); None = el SQL principal.
        'seccion': getattr(hallazgo, 'seccion', None),
        # Líneas de una observación que junta varias (p. ej. tablas sin NOLOCK).
        'lineas': getattr(hallazgo, 'lineas', None),
        # Líneas de cada viñeta ([{nombre, lineas}]): «Ver en el código» las recorre viñeta por viñeta.
        'grupos': getattr(hallazgo, 'grupos', None),
        # Casos poco comunes (p. ej. clave primaria heredada): van en su propio recuadro, para validar con el DBA.
        'pocoComun': getattr(hallazgo, 'poco_comun', False),
        # Consulta lista para copiar que valida el dato en SQL Server (p. ej. el tipo real de una columna).
        'consulta': getattr(hallazgo, 'consulta', None),
        # Siglas por validar de la observación («Aprobar siglas»).
        'siglas': getattr(hallazgo, 'siglas', None),
        # En cuántos nombres aparece cada sigla («En 2 tablas · 11 columnas»).
        'usoSiglas': getattr(hallazgo, 'uso_siglas', None)
        or ({sigla: 1 for sigla in hallazgo.siglas} if getattr(hallazgo, 'siglas', None) else None),
    }


class GenesisHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIRECTORIO_FRONTEND), **kwargs)

    def end_headers(self):
        # index.html siempre se revalida para que cada compilación nueva se vea
        # sin forzar la recarga; los archivos de /assets llevan un hash en el
        # nombre y pueden quedar en caché.
        ruta = urlsplit(self.path).path
        if ruta.startswith('/assets/'):
            self.send_header('Cache-Control', 'public, max-age=31536000, immutable')
        elif not ruta.startswith('/api/'):
            self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == '/api/health':
            self._send_json({'status': 'ok'})
            return
        if parsed.path == '/api/validacion-sql/estado':
            # ¿Esta PC tiene ScriptDom (viene con SSMS) y PowerShell lo puede cargar?
            self._send_json(LECTOR_SCRIPTDOM.estado())
            return
        if not (DIRECTORIO_FRONTEND / 'index.html').is_file():
            self._send_frontend_no_compilado()
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlsplit(self.path)
        if parsed.path == '/api/analizar-plan':
            self._analizar_plan()
            return
        if parsed.path == '/api/analizar-planes':
            self._analizar_planes()
            return
        if parsed.path == '/api/siglas':
            self._aprobar_sigla()
            return
        if parsed.path == '/api/validar-sql':
            self._validar_sql()
            return
        if parsed.path == '/api/bitbucket/leer':
            self._leer_bitbucket()
            return
        if parsed.path != '/api/analizar':
            self.send_error(404, 'Ruta no encontrada')
            return

        try:
            length = int(self.headers.get('Content-Length', '0'))
            raw_body = self.rfile.read(length).decode('utf-8') if length > 0 else '{}'
            payload = json.loads(raw_body or '{}')
        except Exception:
            self._send_json({'error': 'JSON inválido'}, status=400)
            return

        tipo = (payload.get('tipoRevision') or 'tabla').strip()
        # Sin .strip(): quitar las líneas en blanco del inicio correría los
        # números de línea de los hallazgos respecto a lo que ve el usuario.
        # Saltos solo con «\r» → «\n» (usuaria, 9 dic., PRB07): sin «\n», un «--» comentaba el resto del archivo.
        sql_text = normalizar_saltos(payload.get('sqlObject') or '')
        dict_text = normalizar_saltos(payload.get('dictScript') or '')
        indices_text = normalizar_saltos(payload.get('indicesScript') or '')
        # Cajita «Esquema» de Tablas (usuaria, 29 nov.): el esquema casi siempre llega aparte, en su propia carpeta.
        esquema_text = normalizar_saltos(payload.get('esquemaScript') or '')
        es_dbcmaica = bool(payload.get('esDbcmaica', False))
        es_del_motor = bool(payload.get('esDelMotor', False))
        modo_revision = (payload.get('modoRevision') or 'diccionario').strip()

        # En Tablas se puede revisar solo el índice de una tabla que ya existe (sin su script).
        solo_indices = (tipo == 'tabla_estructura' or modo_revision == 'tabla_estructura') and (
            indices_text.strip() or esquema_text.strip())
        if not sql_text.strip() and not solo_indices:
            self._send_json({'error': 'Debes completar el SQL del objeto.'}, status=400)
            return

        # En diccionarios, el tipo se toma del propio SQL: una tabla revisada
        # con las reglas de procedimientos devolvería 0 hallazgos en silencio.
        if tipo in ('tabla', 'procedimiento', 'funcion') and modo_revision != 'tabla_estructura':
            detectado = detectar_objeto(sql_text)
            if detectado is None:
                self._send_json({
                    'error': 'No se reconoce el objeto: pega el CREATE/ALTER TABLE, PROCEDURE o '
                             'FUNCTION que documenta el diccionario.'
                }, status=400)
                return
            tipo = detectado

        faltante = None
        try:
            if tipo == 'reporte':
                hallazgos = verificar_reporte(sql_text)
            elif tipo == 'procedimiento_normal':
                # Pestaña «Función» de Procedimientos (usuaria, 29 nov.): las reglas de función. Si la pantalla no lo
                # dice, se mira el código (un CREATE/ALTER FUNCTION sin procedimiento).
                tipo_objeto = (payload.get('tipoObjeto') or '').strip()
                if tipo_objeto == 'funcion' or (not tipo_objeto and es_funcion(sql_text)):
                    hallazgos = verificar_funcion(sql_text)
                elif tipo_objeto == 'script':
                    hallazgos = verificar_script(sql_text)
                else:
                    hallazgos = verificar_procedimiento_normal(sql_text, es_del_motor)
            elif tipo in ('procedimiento', 'funcion'):
                # La función se revisa con las mismas reglas que el procedimiento (usuaria, 11 nov.).
                hallazgos = verificar_diccionario(sql_text, dict_text, tipo)
                # Con varios objetos en el script, el faltante se arma uno por uno.
                faltante = unir_faltantes([
                    diccionario_faltante_procedimiento(texto, diccionario, tipo)
                    for texto, diccionario in diccionario_por_procedimiento(sql_text, dict_text, tipo)
                ])
            elif tipo == 'tabla_estructura' or modo_revision == 'tabla_estructura':
                hallazgos = verificar_tabla(sql_text, es_dbcmaica) if sql_text.strip() else []
                # Un CREATE SCHEMA se revisa aquí mismo, con sus tres reglas (usuaria, 29 nov.).
                if tiene_esquema(sql_text):
                    # El «;;» del script ya lo revisa la tabla: no se repite la observación.
                    hallazgos += verificar_esquema(sql_text, con_punto_y_coma=False, solo_lotes_del_esquema=True)
                if esquema_text.strip():
                    hallazgos += verificar_esquema(esquema_text, seccion='esquema')
                if indices_text.strip():
                    hallazgos += verificar_indices(indices_text, sql_text)
            else:
                hallazgos = verificar_diccionario_tablas(sql_text, dict_text)
                faltante = unir_faltantes([
                    diccionario_faltante_tabla(texto, diccionario)
                    for texto, diccionario in diccionario_por_tabla(sql_text, dict_text)
                ])
        except Exception as exc:  # pragma: no cover - safety net for runtime errors
            self._send_json({'error': f'Error al ejecutar el analizador: {exc}'}, status=500)
            return

        resumen = {
            'critico': 0,
            'alto': 0,
            'medio': 0,
            'bajo': 0,
        }
        for hallazgo in hallazgos:
            severidad = str(hallazgo.severidad.value).lower()
            if severidad in resumen:
                resumen[severidad] += 1
        hallazgos_serializados = [_serializar_hallazgo(hallazgo) for hallazgo in hallazgos]

        # Validador SQL Server, aparte de las buenas prácticas (pestañas de la usuaria, 22 nov.). Si falla, la revisión
        # de buenas prácticas se entrega igual: el validador nunca la detiene.
        try:
            es_script = tipo == 'procedimiento_normal' and (payload.get('tipoObjeto') or '').strip() == 'script'
            validacion = validar_para_modulo('script' if es_script else tipo, sql_text, dict_text, indices_text, hallazgos,
                                             esquema_text if tipo == 'tabla_estructura' else '')
        except Exception as exc:  # pragma: no cover - red de seguridad
            validacion = {'disponible': False, 'motivo': f'No se pudo ejecutar el Validador SQL Server: {exc}'}
        if validacion is not None and validacion.get('disponible'):
            validacion = {**validacion, 'hallazgos': [_serializar_hallazgo(h) for h in validacion['hallazgos']]}

        self._send_json({
            'tipoRevision': tipo,
            'resumen': resumen,
            'hallazgos': hallazgos_serializados,
            # «Generar diccionario faltante»: script de lo que falta documentar (o None).
            'diccionarioFaltante': faltante,
            # Validador SQL Server: {disponible, alcance, hallazgos} o {disponible: False, motivo}; null si no aplica.
            'validacion': validacion,
        })

    def _validar_sql(self):
        """Validación SQL Server: errores de estructura que haría SQL Server, leídos con ScriptDom."""
        try:
            longitud = int(self.headers.get('Content-Length', '0'))
            datos = json.loads(self.rfile.read(longitud).decode('utf-8') or '{}') if longitud > 0 else {}
        except (ValueError, json.JSONDecodeError):
            self._send_json({'error': 'JSON inválido'}, status=400)
            return
        sql_text = normalizar_saltos(datos.get('sql') or '')
        if not sql_text.strip():
            self._send_json({'error': 'Debes pegar el código SQL.'}, status=400)
            return
        hallazgos = validar_estructura(sql_text)
        estado = LECTOR_SCRIPTDOM.estado()
        if hallazgos is None:
            self._send_json({'error': estado.get('motivo') or 'ScriptDom no está disponible en esta PC.',
                             'estado': estado}, status=503)
            return
        self._send_json({
            'estado': estado,
            'hallazgos': [
                {'linea': h.linea, 'origen': h.origen.value, 'severidad': h.severidad.value, 'regla': h.regla,
                 'mensaje': h.mensaje, 'lineas': getattr(h, 'lineas', None),
                 'inicioQueHacer': getattr(h, 'inicio_que_hacer', None),
                 # Tabla por tabla, para mostrarlo como tabla y recorrerlo (ISNULL desde 3 tablas).
                 'grupos': getattr(h, 'grupos', None),
                 # Consulta para validar si las columnas aceptan NULL (ISNULL sobre columnas).
                 'consulta': getattr(h, 'consulta', None)}
                for h in hallazgos
            ],
        })

    def _pedido_local(self) -> bool:
        """
        La lectura de Bitbucket usa el token guardado en esta PC: solo la puede pedir esta misma PC, desde la pantalla
        de Genesis. Así otra PC de la red o una página web cualquiera no pueden leer el repositorio con ese token.
        """
        if self.client_address[0] not in ('127.0.0.1', '::1', '::ffff:127.0.0.1'):
            return False
        origen = self.headers.get('Origin')
        if origen and urlsplit(origen).hostname not in ('localhost', '127.0.0.1', '[::1]', '::1'):
            return False
        return (self.headers.get('Content-Type') or '').split(';')[0].strip().lower() == 'application/json'

    def _leer_bitbucket(self):
        # Sin cabeceras CORS: esta respuesta trae código del repositorio y solo la puede leer Genesis.
        if not self._pedido_local():
            self._send_json({'error': 'La lectura de Bitbucket solo se puede pedir desde Genesis en esta PC.'},
                            status=403, cors=False)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            payload = json.loads(self.rfile.read(length).decode('utf-8') if length > 0 else '{}')
            enlace = leer_enlace(payload.get('enlace') if isinstance(payload, dict) else None)
        except EnlaceInvalido as exc:
            self._send_json({'error': str(exc)}, status=400, cors=False)
            return
        except Exception:
            self._send_json({'error': 'JSON inválido'}, status=400, cors=False)
            return
        try:
            resultado = leer_cambio(enlace, ClienteBitbucket(leer_credencial()))
        except SinCredencial as exc:
            respuesta = {'error': str(exc)}
            if exc.falta_token:
                # La pantalla arma el aviso «Falta conectar esta PC» con el comando listo para copiar.
                respuesta.update({'codigo': 'sin_token', 'comando': COMANDO_GUARDAR})
            self._send_json(respuesta, status=503, cors=False)
            return
        except ErrorBitbucket as exc:
            # Nunca 404 hacia la pantalla: ahí 404 significa «el servidor no tiene la conexión».
            self._send_json({'error': str(exc)}, status=502, cors=False)
            return
        except Exception as exc:  # pragma: no cover - red de seguridad
            self._send_json({'error': f'No se pudo leer el link de Bitbucket: {type(exc).__name__}.'},
                            status=500, cors=False)
            return
        self._send_json(resultado, cors=False)

    def _aprobar_sigla(self):
        """Guarda una sigla aprobada desde la pantalla en el glosario de esta PC."""
        try:
            longitud = int(self.headers.get('Content-Length', '0'))
            if longitud <= 0 or longitud > 10_000:
                raise ValueError('Solicitud inválida.')
            datos = json.loads(self.rfile.read(longitud).decode('utf-8') or '{}')
            sigla = aprobar_sigla(datos.get('sigla', ''), datos.get('significado', ''))
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({'error': str(exc)}, status=400)
            return
        except OSError:
            self._send_json({'error': 'No se pudo guardar la sigla en el glosario.'}, status=500)
            return
        self._send_json({'sigla': sigla, 'significado': significado_sigla(sigla)})

    def _analizar_plan(self):
        limite_bytes = MAXIMO_POR_ARCHIVO
        try:
            longitud = int(self.headers.get('Content-Length', '0'))
            if longitud <= 0 or longitud > limite_bytes:
                self._send_json({'error': f'El archivo debe tener entre 1 byte y {MAXIMO_POR_ARCHIVO_MB} MB.'}, status=400)
                return

            tipo_contenido = self.headers.get_content_type()
            frontera = self.headers.get_boundary()
            if tipo_contenido != 'multipart/form-data' or not frontera:
                self._send_json({'error': 'La solicitud debe ser multipart/form-data.'}, status=400)
                return

            cuerpo = self.rfile.read(longitud)
            encabezado = (
                f'Content-Type: multipart/form-data; boundary={frontera}\r\n'
                'MIME-Version: 1.0\r\n\r\n'
            ).encode('utf-8')
            formulario = BytesParser(policy=default).parsebytes(encabezado + cuerpo)
            parte_plan = next(
                (
                    parte for parte in formulario.iter_parts()
                    if parte.get_content_disposition() == 'form-data'
                    and parte.get_filename()
                ),
                None,
            )
            if parte_plan is None:
                self._send_json({'error': 'Debes seleccionar un archivo .sqlplan.'}, status=400)
                return

            nombre = parte_plan.get_filename()
            if not nombre.lower().endswith('.sqlplan'):
                self._send_json({'error': 'Solo se aceptan archivos con extensión .sqlplan.'}, status=400)
                return

            contenido = parte_plan.get_payload(decode=True) or b''
            area, limite = _area_y_limite(formulario)
            # Mismo análisis que cada plan de un lote (app/analizadores/planes_ejecucion/servicio.py).
            resultado = analizar_plan_completo(nombre, contenido, area, limite)
        except ET.ParseError:
            self._send_json({'error': 'El archivo no contiene un plan XML válido de SQL Server.'}, status=400)
            return
        except (TypeError, ValueError) as exc:
            self._send_json({'error': f'No se pudo leer el archivo: {exc}'}, status=400)
            return
        except Exception as exc:  # pragma: no cover - red de seguridad del endpoint HTTP
            self._send_json({'error': f'Error interno al analizar el plan: {exc}'}, status=500)
            return
        self._send_json(resultado)

    def _analizar_planes(self):
        """Revisión por lote: varios .sqlplan, .zip, .rar o .pesession en una sola subida (campo «planes»)."""
        limite_bytes = 200 * 1024 * 1024
        try:
            longitud = int(self.headers.get('Content-Length', '0'))
            if longitud <= 0 or longitud > limite_bytes:
                self._send_json({'error': 'Los archivos deben sumar entre 1 byte y 200 MB.'}, status=400)
                return

            tipo_contenido = self.headers.get_content_type()
            frontera = self.headers.get_boundary()
            if tipo_contenido != 'multipart/form-data' or not frontera:
                self._send_json({'error': 'La solicitud debe ser multipart/form-data.'}, status=400)
                return

            cuerpo = self.rfile.read(longitud)
            encabezado = (
                f'Content-Type: multipart/form-data; boundary={frontera}\r\n'
                'MIME-Version: 1.0\r\n\r\n'
            ).encode('utf-8')
            formulario = BytesParser(policy=default).parsebytes(encabezado + cuerpo)
            archivos = [
                (parte.get_filename(), parte.get_payload(decode=True) or b'')
                for parte in formulario.iter_parts()
                if parte.get_content_disposition() == 'form-data' and parte.get_filename()
            ]
            if not archivos:
                self._send_json({'error': 'Debes seleccionar al menos un plan, .zip, .rar o .pesession.'}, status=400)
                return

            area, limite = _area_y_limite(formulario)
            resultado = analizar_lote(archivos, area, limite)
        except (TypeError, ValueError) as exc:
            self._send_json({'error': f'No se pudieron leer los archivos: {exc}'}, status=400)
            return
        except Exception as exc:  # pragma: no cover - red de seguridad del endpoint HTTP
            self._send_json({'error': f'Error interno al analizar los planes: {exc}'}, status=500)
            return
        if not resultado['planes']:
            self._send_json({
                'error': 'No se encontró ningún plan de ejecución en lo que subiste.',
                'ignorados': resultado['ignorados'],
            }, status=400)
            return
        self._send_json(resultado)

    def _send_json(self, payload, status=200, cors=True):
        body = json.dumps(payload).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if cors:
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # El navegador canceló la solicitud (por ejemplo, al cambiar de pestaña).
            return

    def _send_frontend_no_compilado(self):
        body = (
            '<!DOCTYPE html><html lang="es"><meta charset="utf-8">'
            '<title>Genesis</title>'
            '<p>Falta la pantalla compilada (<code>frontend\\dist</code>). '
            'Ejecuta <code>git pull</code> en la carpeta de Genesis, '
            'reinicia el servidor y recarga la página.</p>'
        ).encode('utf-8')
        self.send_response(503)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


# Código de salida del servidor cuando el puerto ya está en uso.
_SALIDA_PUERTO_OCUPADO = 3


def _archivos_del_backend():
    """Fecha de modificación de server.py y de cada .py de app/ (para recargar al cambiar)."""
    raiz = Path(__file__).resolve().parent
    archivos = [raiz / 'server.py', *(raiz / 'app').rglob('*.py')]
    return {str(ruta): ruta.stat().st_mtime for ruta in archivos if ruta.exists()}


def _vigilar_y_recargar():
    """
    Ejecuta el servidor en un proceso hijo y lo reinicia solo cada vez que cambia
    un archivo .py del backend: así basta con recargar la página (Ctrl + F5).
    Con --sin-recarga el servidor corre directo, sin vigilante.
    """
    import subprocess
    import time

    entorno = {**os.environ, 'GENESIS_SERVIDOR_HIJO': '1'}
    comando = [sys.executable, str(Path(__file__).resolve())]
    print('Recarga automática activa: el servidor se reinicia solo al cambiar el código.')
    hijo = subprocess.Popen(comando, env=entorno)
    vistos = _archivos_del_backend()
    avisado = False
    try:
        while True:
            time.sleep(1)
            actuales = _archivos_del_backend()
            if actuales != vistos:
                vistos = actuales
                avisado = False
                print('Cambios en el código: reiniciando el servidor...')
                if hijo.poll() is None:
                    hijo.terminate()
                    hijo.wait()
                hijo = subprocess.Popen(comando, env=entorno)
            elif hijo.poll() is not None and hijo.returncode != 0:
                if hijo.returncode == _SALIDA_PUERTO_OCUPADO:
                    sys.exit(hijo.returncode)  # otro servidor ya usa el puerto: no se insiste
                # Error en el código: se espera al siguiente cambio y se vuelve a intentar.
                if not avisado:
                    print('El servidor no pudo iniciar por un error en el código; '
                          'se reintentará al guardar el siguiente cambio.')
                    avisado = True
    except KeyboardInterrupt:
        pass
    finally:
        if hijo.poll() is None:
            hijo.terminate()
            hijo.wait()


def _iniciar_servidor():
    # En Windows, SO_REUSEADDR deja que dos servidores escuchen el mismo puerto y
    # el viejo sigue respondiendo en silencio. Sin él, un segundo arranque falla.
    if os.name == 'nt':
        ThreadingHTTPServer.allow_reuse_address = False
    server = None
    puerto = int(os.environ.get('GENESIS_PUERTO', '8000'))
    # Tras una recarga, el puerto puede tardar un instante en liberarse.
    intentos = 10 if os.environ.get('GENESIS_SERVIDOR_HIJO') else 1
    for intento in range(intentos):
        try:
            server = ThreadingHTTPServer(('0.0.0.0', puerto), GenesisHandler)
            break
        except OSError:
            if intento + 1 < intentos:
                import time
                time.sleep(0.3)
    if server is None:
        print(f'El puerto {puerto} ya está en uso: Genesis probablemente ya está corriendo.')
        print('Cierre el otro servidor (Ctrl + C en su terminal) y vuelva a iniciar este.')
        sys.exit(_SALIDA_PUERTO_OCUPADO)
    if not ortografia.disponible():
        print('AVISO: falta app/reglas/diccionario_es_pe.txt.gz; no se revisará la ortografía de los diccionarios.')
        print('       Actualice el proyecto con: git pull')
    # Las descripciones sugeridas cargan spaCy y el diccionario (unos segundos): se precargan
    # en segundo plano para que el primer «Generar diccionario faltante» responda al instante.
    # Lo mismo el diccionario de español de la ortografía (~3 s la primera vez).
    import threading
    from app.analizadores import descripciones_sugeridas
    threading.Thread(target=descripciones_sugeridas.precargar, daemon=True).start()
    threading.Thread(target=lambda: ortografia.palabras_mal_escritas('precarga'), daemon=True).start()
    print(f'Servidor Genesis corriendo en http://localhost:{puerto}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    if os.environ.get('GENESIS_SERVIDOR_HIJO') or '--sin-recarga' in sys.argv:
        _iniciar_servidor()
    else:
        _vigilar_y_recargar()
