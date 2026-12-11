/**
 * Tipos de revisión que entiende el endpoint POST /api/analizar.
 *
 * Cada tipo define cómo se presenta el formulario (qué campos se muestran,
 * etiquetas y ayudas), con qué scripts de ejemplo se precarga y, si la tiene,
 * qué demo con errores se analiza con "Ver ejemplo". El valor de
 * `id` es exactamente el `tipoRevision` que espera el backend.
 */

import {
  DEMO_NORMAL,
  DEMO_REPORTE,
  DEMO_INDICES,
  DEMO_TABLA,
  DICCIONARIO_FUNCION,
  DICCIONARIO_PROCEDIMIENTO,
  DICCIONARIO_TABLA,
  FIRMA_FUNCION,
  FIRMA_PROCEDIMIENTO,
  INDICES_TABLA,
  SQL_NORMAL,
  SQL_REPORTE,
  SQL_TABLA,
} from './ejemplos';

const NOMBRE_TABLA = 'Nombre de la tabla';
const NOMBRE_PROCEDIMIENTO = 'Nombre del procedimiento';

export const REVISIONES = {
  tabla: {
    id: 'tabla',
    etiquetaSelector: 'Diccionario de tabla',
    etiquetaObjeto: NOMBRE_TABLA,
    sql: {
      etiqueta: 'SQL de la tabla (CREATE / ALTER)',
      ayuda: 'Pega aquí el código CREATE TABLE o ALTER TABLE.',
    },
    diccionario: {
      etiqueta: 'Código del diccionario de tabla',
      objetivo: 'la tabla y sus columnas',
    },
    ejemplo: { sql: SQL_TABLA, diccionario: DICCIONARIO_TABLA, nombre: 'CLICKTOPAY.Cliente' },
  },
  procedimiento: {
    id: 'procedimiento',
    etiquetaSelector: 'Diccionario de procedimiento',
    etiquetaObjeto: NOMBRE_PROCEDIMIENTO,
    sql: {
      etiqueta: 'SQL del procedimiento',
      ayuda: 'Pega solo hasta el AS; no es necesario copiar todo el procedimiento.',
    },
    diccionario: {
      etiqueta: 'Código del diccionario de procedimiento',
      objetivo: 'el procedimiento y sus parámetros',
    },
    ejemplo: { sql: FIRMA_PROCEDIMIENTO, diccionario: DICCIONARIO_PROCEDIMIENTO, nombre: 'CLICKTOPAY.PA_Cliente_Sel_PorId' },
  },
  // Diccionario de función: mismas reglas que el de procedimiento (usuaria, 11 nov.).
  funcion: {
    id: 'funcion',
    etiquetaSelector: 'Diccionario de función',
    etiquetaObjeto: 'Nombre de la función',
    sql: {
      etiqueta: 'SQL de la función',
      ayuda: 'Pega solo hasta el AS; no es necesario copiar toda la función.',
    },
    diccionario: {
      etiqueta: 'Código del diccionario de función',
      objetivo: 'la función y sus parámetros',
    },
    ejemplo: { sql: FIRMA_FUNCION, diccionario: DICCIONARIO_FUNCION, nombre: 'CLICKTOPAY.FN_Cliente_Nombre' },
  },
  reporte: {
    id: 'reporte',
    etiquetaObjeto: NOMBRE_PROCEDIMIENTO,
    sql: {
      etiqueta: 'SQL del procedimiento de reporte',
      ayuda: 'Pega aquí el CREATE o ALTER PROCEDURE completo para aplicar las reglas de reportes.',
    },
    diccionario: null,
    ejemplo: { sql: SQL_REPORTE, diccionario: '', nombre: 'dbo.PA_GDD_Reporte_Sel_Resumen' },
    demo: { sql: DEMO_REPORTE, diccionario: '', nombre: 'dbo.PA_GDD_Cliente_Sel_Resumen' },
  },
  procedimiento_normal: {
    id: 'procedimiento_normal',
    etiquetaObjeto: NOMBRE_PROCEDIMIENTO,
    sql: {
      etiqueta: 'SQL del procedimiento normal',
      ayuda: 'Pega aquí el CREATE o ALTER PROCEDURE para aplicar las reglas generales.',
    },
    // Pestañas sobre la cajita del código (usuaria, 29 nov.): qué objeto se pega. Genesis elige sola al pegar y se
    // puede cambiar con un clic. Por ahora solo cambia la pantalla; las reglas por tipo van después.
    tiposObjeto: {
      procedimiento: {
        etiqueta: 'Procedimiento',
        nombre: NOMBRE_PROCEDIMIENTO,
        sql: {
          etiqueta: 'SQL del procedimiento normal',
          ayuda: 'Pega aquí el CREATE o ALTER PROCEDURE para aplicar las reglas generales.',
        },
        placeholder: 'CREATE PROCEDURE ...',
      },
      funcion: {
        etiqueta: 'Función',
        nombre: 'Nombre de la función',
        sql: {
          etiqueta: 'SQL de la función',
          ayuda: 'Pega aquí el CREATE o ALTER FUNCTION para revisar sus buenas prácticas.',
        },
        placeholder: 'CREATE FUNCTION ...',
      },
      script: {
        etiqueta: 'Script de datos',
        nombre: 'Nombre del script',
        sql: {
          etiqueta: 'Script de datos',
          ayuda: 'Pega aquí el script (INSERT, UPDATE, DELETE…) que se ejecuta una sola vez.',
        },
        placeholder: 'INSERT / UPDATE / DELETE ...',
      },
    },
    diccionario: null,
    // Los procedimientos del motor de base de datos pueden usar SELECT *.
    permiteMotor: true,
    ejemplo: { sql: SQL_NORMAL, diccionario: '', nombre: 'dbo.PA_Cliente_Actualizar' },
    demo: { sql: DEMO_NORMAL, diccionario: '', nombre: 'dbo.PA_Cliente_Upd_Estado' },
  },
  tabla_estructura: {
    id: 'tabla_estructura',
    etiquetaObjeto: NOMBRE_TABLA,
    permiteDbcmaica: true,
    sql: {
      etiqueta: 'Script de tabla (CREATE / ALTER)',
      ayuda: 'Pega aquí el script completo de CREATE TABLE o ALTER TABLE.',
    },
    diccionario: null,
    // Segunda cajita, opcional: los CREATE INDEX que acompañan al script de la tabla.
    indices: {
      etiqueta: 'Índices de la tabla',
      ayuda: 'Pega aquí los CREATE INDEX de la tabla, si el script los trae.',
    },
    // Barra plegada «Añadir esquema» (usuaria, 29 nov.): el esquema llega aparte, en su propia carpeta.
    esquema: {
      etiqueta: 'Esquema',
      ayuda: 'Si el cambio crea un esquema nuevo, pega aquí su CREATE SCHEMA.',
    },
    ejemplo: { sql: SQL_TABLA, diccionario: '', indices: INDICES_TABLA, nombre: 'CLICKTOPAY.Cliente' },
    demo: { sql: DEMO_TABLA, diccionario: '', indices: DEMO_INDICES, nombre: 'TB_cliente_datos' },
  },
};

/**
 * Opciones del selector "Tipo de revisión" de la vista Diccionarios: diccionarios
 * de procedimientos, de funciones y de tablas. Reportes y procedimientos normales
 * tienen su propia pestaña.
 */
export const OPCIONES_SELECTOR = ['procedimiento', 'funcion', 'tabla'].map((id) => REVISIONES[id]);

/** Construye el cuerpo que espera POST /api/analizar. */
export function construirSolicitud(tipoRevision, campos) {
  return {
    tipoRevision,
    modoRevision: tipoRevision === 'tabla_estructura' ? 'tabla_estructura' : 'diccionario',
    objetoNombre: campos.objetoNombre,
    sqlObject: campos.sqlObject,
    dictScript: campos.dictScript,
    indicesScript: campos.indicesScript ?? '',
    esquemaScript: campos.esquemaScript ?? '',
    // Procedimientos: 'procedimiento' | 'funcion' | 'script' (pestañas, 29 nov.).
    tipoObjeto: campos.tipoObjeto ?? '',
    esDbcmaica: campos.esDbcmaica,
    esDelMotor: Boolean(campos.esDelMotor),
  };
}
