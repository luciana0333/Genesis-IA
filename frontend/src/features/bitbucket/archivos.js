/**
 * Contrato de los archivos que llegan de Bitbucket y a qué módulo de Genesis va cada uno.
 *
 * El backend (POST /api/bitbucket/leer) devuelve:
 *   {
 *     origen:   { tipo: 'pr' | 'rama' | 'commit', espacio, repositorio, referencia, enlace, titulo?, autor? },
 *     archivos: [{
 *       id,          // único en la respuesta
 *       ruta,        // 'Tablas/89PSA2026_CREATE_TABLE_OCR.sql'
 *       estado,      // 'agregado' | 'modificado' | 'renombrado' | 'eliminado'
 *       tipo,        // ver TIPOS
 *       objeto,      // 'OCR.Documento' o null si no se reconoce
 *       contenido,   // texto del archivo en la versión del desarrollador ('' si se eliminó)
 *       firma,       // procedimientos, reportes y funciones: CREATE/ALTER con nombre y parámetros, hasta antes del AS
 *       creaNuevo,   // procedimientos y reportes: CREATE que de verdad es nuevo (por las fechas de su encabezado)
 *       pareja,      // id de la tabla a la que pertenecen unos índices (en un diccionario, el primer objeto que documenta)
 *       dudoso,      // true: el tipo no se distingue con seguridad (¿reporte o procedimiento?) y se pregunta
 *       motivo,      // por qué se clasificó así (se muestra como ayuda)
 *     }],
 *   }
 *
 * La pantalla nunca adivina: si el backend marca un archivo como dudoso, la usuaria elige el módulo.
 */

export const MODULOS = {
  tabla: { etiqueta: 'Tablas', vista: 'tabla', ruta: 'tablas', tipoRevision: 'tabla_estructura' },
  diccionario_tabla: { etiqueta: 'Diccionarios', vista: 'diccionario', ruta: 'diccionarios', tipoRevision: 'tabla' },
  diccionario_procedimiento: {
    etiqueta: 'Diccionarios', vista: 'diccionario', ruta: 'diccionarios', tipoRevision: 'procedimiento',
  },
  diccionario_funcion: { etiqueta: 'Diccionarios', vista: 'diccionario', ruta: 'diccionarios', tipoRevision: 'funcion' },
  procedimiento: { etiqueta: 'Procedimientos', vista: 'normal', ruta: 'procedimientos', tipoRevision: 'procedimiento_normal' },
  reporte: { etiqueta: 'Reportes', vista: 'reporte', ruta: 'reportes', tipoRevision: 'reporte' },
};

/** Qué es cada tipo de archivo y en qué módulos se puede revisar (el primero es el sugerido). */
export const TIPOS = {
  tabla: { etiqueta: 'Tabla', icono: 'tabla', modulos: ['tabla'] },
  indices: { etiqueta: 'Índices', icono: 'tabla', modulos: [] },
  diccionario_tabla: { etiqueta: 'Diccionario de tabla', icono: 'libro', modulos: ['diccionario_tabla'] },
  diccionario_procedimiento: {
    etiqueta: 'Diccionario de procedimiento', icono: 'libro', modulos: ['diccionario_procedimiento'],
  },
  diccionario_funcion: { etiqueta: 'Diccionario de función', icono: 'libro', modulos: ['diccionario_funcion'] },
  procedimiento: { etiqueta: 'Procedimiento', icono: 'codigo', modulos: ['procedimiento', 'reporte'] },
  reporte: { etiqueta: 'Reporte', icono: 'codigo', modulos: ['reporte', 'procedimiento'] },
  // La función se revisa en Procedimientos, pestaña «Función» (usuaria, 29 nov.).
  funcion: { etiqueta: 'Función', icono: 'codigo', modulos: ['procedimiento'] },
  esquema: { etiqueta: 'Esquema', icono: 'tabla', modulos: ['tabla'] },
  // Carpeta Scripts: Procedimientos, pestaña «Script de datos» (usuaria, 29 nov.).
  datos: { etiqueta: 'Script de datos', icono: 'codigo', modulos: ['procedimiento'] },
  otro: { etiqueta: 'Otro script', icono: 'otro', modulos: [] },
};

/**
 * Qué objetos del cambio revisa cada diccionario (usuaria, 9 dic.): el PR es un solo conjunto de cambios, así que
 * su diccionario de procedimientos (DD_PA) se revisa contra todos los procedimientos y reportes del PR juntos, como
 * ella los pega en Diccionarios; lo mismo el de tablas (DD_TB) con todas las tablas y el de funciones.
 */
const DOCUMENTA = {
  diccionario_procedimiento: { tipos: ['procedimiento', 'reporte'], uno: 'procedimiento', varios: 'procedimientos' },
  diccionario_tabla: { tipos: ['tabla'], uno: 'tabla', varios: 'tablas' },
  diccionario_funcion: { tipos: ['funcion'], uno: 'función', varios: 'funciones' },
};

const vigente = (archivo) => archivo.estado !== 'eliminado';

export const ID_DICCIONARIO_FALTANTE = 'faltante:diccionario_procedimiento';

/**
 * Si el PR trae procedimientos nuevos (CREATE) y ningún diccionario de procedimientos, se agrega una revisión de
 * diccionario «que no viene en el cambio» solo con esos procedimientos (usuaria, 9 dic.). Si todos son ALTER, o el
 * CREATE ya existía por su encabezado, no se agrega nada: ya están documentados.
 */
export function conDiccionarioFaltante(archivos) {
  const vigentes = archivos.filter(vigente);
  if (vigentes.some((archivo) => archivo.tipo === 'diccionario_procedimiento')) return archivos;
  if (!vigentes.some((archivo) => DOCUMENTA.diccionario_procedimiento.tipos.includes(archivo.tipo) && archivo.creaNuevo)) {
    return archivos;
  }
  return [...archivos, {
    id: ID_DICCIONARIO_FALTANTE,
    ruta: 'Diccionario de procedimientos',
    estado: 'faltante',
    tipo: 'diccionario_procedimiento',
    objeto: null,
    contenido: '',
    pareja: null,
    dudoso: false,
    motivo: 'El cambio trae procedimientos nuevos (CREATE) y ningún diccionario de procedimientos.',
  }];
}

/** Los diccionarios del mismo tipo que trae el cambio: el primero se revisa y los demás van junto con él. */
function diccionariosDelMismoTipo(archivo, archivos) {
  return archivos.filter((otro) => otro.tipo === archivo.tipo && vigente(otro));
}

export function tipoDe(archivo) {
  return TIPOS[archivo.tipo] ?? TIPOS.otro;
}

export function nombreArchivo(ruta) {
  return ruta.split('/').pop();
}

export function carpetaArchivo(ruta) {
  const partes = ruta.split('/');
  return partes.length > 1 ? `${partes.slice(0, -1).join('/')}/` : '';
}

/**
 * Cómo queda cada archivo en la lista del paso 2:
 *   'revisar'   → tiene módulo (o la usuaria lo eligió)
 *   'confirmar' → dudoso y sin respuesta todavía
 *   'adjunto'   → índices que se revisan junto con su tabla, o un segundo diccionario del mismo tipo (va con el primero)
 *   'omitido'   → la usuaria eligió no revisarlo
 *   'sinReglas' → datos, funciones sin diccionario y otros scripts (los esquemas van a Tablas, 29 nov.)
 *   'eliminado' → el archivo se borró en el cambio
 */
export function situacion(archivo, eleccion, archivos = []) {
  if (archivo.estado === 'eliminado') return 'eliminado';
  if (archivo.tipo === 'indices' && archivo.pareja) return 'adjunto';
  if (DOCUMENTA[archivo.tipo]) {
    const delMismoTipo = diccionariosDelMismoTipo(archivo, archivos);
    if (delMismoTipo.length > 1 && delMismoTipo[0].id !== archivo.id) return 'adjunto';
  }
  if (!tipoDe(archivo).modulos.length) return 'sinReglas';
  if (eleccion === 'ninguno') return 'omitido';
  if (eleccion) return 'revisar';
  return archivo.dudoso ? 'confirmar' : 'revisar';
}

/** Módulo con el que se revisa: el que eligió la usuaria o, si no hay duda, el sugerido. */
export function moduloDe(archivo, eleccion, archivos = []) {
  if (situacion(archivo, eleccion, archivos) !== 'revisar') return null;
  return eleccion ?? tipoDe(archivo).modulos[0];
}

/**
 * Lo que necesita el módulo para revisar el archivo, igual que si se pegara a mano:
 * { modulo, tipoRevision, campos } o { error } si falta algo (p. ej. el objeto que documenta un diccionario).
 */
export function armarRevision(archivo, modulo, archivos) {
  const destino = MODULOS[modulo];
  if (!destino) return { error: 'No tiene un módulo de revisión.' };
  const base = {
    objetoNombre: archivo.objeto ?? nombreArchivo(archivo.ruta),
    sqlObject: archivo.contenido,
    dictScript: '',
    indicesScript: '',
    esDbcmaica: false,
    esDelMotor: false,
  };

  if (modulo === 'tabla' && archivo.tipo === 'esquema') {
    // El esquema llega en su propia carpeta: va a la cajita «Esquema» de Tablas, no a la de la tabla (29 nov.).
    return { modulo, tipoRevision: destino.tipoRevision, campos: { ...base, sqlObject: '', esquemaScript: archivo.contenido } };
  }

  if (modulo === 'tabla') {
    // Los CREATE INDEX de la tabla que vienen en otro archivo van en la cajita de índices.
    const indices = archivos.filter((otro) => otro.tipo === 'indices' && otro.pareja === archivo.id && otro.estado !== 'eliminado');
    return { modulo, tipoRevision: destino.tipoRevision, campos: { ...base, indicesScript: indices.map((i) => i.contenido).join('\n\n') } };
  }

  if (modulo.startsWith('diccionario_')) {
    // Todos los objetos del cambio contra todo su diccionario; de los procedimientos y funciones, solo la firma.
    const documenta = DOCUMENTA[modulo];
    // Sin diccionario en el cambio: solo los procedimientos nuevos (los ALTER ya están documentados).
    const faltante = archivo.estado === 'faltante';
    const objetos = archivos.filter((otro) => documenta.tipos.includes(otro.tipo) && vigente(otro) && (!faltante || otro.creaNuevo));
    if (!objetos.length) {
      return { error: `El cambio no trae ${documenta.varios} para revisar con este diccionario: se revisa pegándolos a mano en Diccionarios.` };
    }
    const diccionarios = diccionariosDelMismoTipo(archivo, archivos);
    const dictScript = (diccionarios.length ? diccionarios : [archivo]).map((dic) => dic.contenido).join('\n\n');
    const sqlObject = objetos
      .map((objeto) => (modulo === 'diccionario_tabla' ? objeto.contenido : objeto.firma ?? objeto.contenido))
      .join('\n\n');
    const objetoNombre = objetos.length === 1 ? (objetos[0].objeto ?? base.objetoNombre) : `${objetos.length} ${documenta.varios} del cambio`;
    return {
      modulo,
      tipoRevision: destino.tipoRevision,
      campos: { ...base, objetoNombre, sqlObject, dictScript },
      detalle: objetos.length === 1 ? `con 1 ${documenta.uno}` : `con ${objetos.length} ${documenta.varios}`,
    };
  }

  // Una función va a Procedimientos con la pestaña «Función» ya elegida.
  const tipoObjeto = { funcion: 'funcion', datos: 'script' }[archivo.tipo];
  return { modulo, tipoRevision: destino.tipoRevision, campos: tipoObjeto ? { ...base, tipoObjeto } : base };
}

/** Orden del resumen: primero los archivos con observaciones más graves. */
export function pesoGravedad(conteo) {
  if (!conteo) return 0;
  return conteo.critico * 1e6 + conteo.alto * 1e4 + conteo.medio * 1e2 + conteo.bajo;
}
