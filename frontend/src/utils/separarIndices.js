/**
 * Separa los CREATE INDEX de un script de tablas (usuaria, 7 dic., PRB03 89PSA2026_CREATE_TABLE_OCR): quien copia y
 * pega el script completo en la cajita de Tablas ya no tiene que cortar los índices y pegarlos en la cajita Índices.
 *
 * Solo actúa si el script trae una tabla física (CREATE TABLE, no #temporal) y al menos un CREATE INDEX: con solo la
 * tabla o solo índices todo queda como estaba. Los UNIQUE y PK dentro del CREATE TABLE son de la tabla y se quedan.
 */

// Lo que empieza otra instrucción: si aparece al inicio de una línea, el índice anterior (sin «;») ya terminó.
const SIGUIENTE_INSTRUCCION = /^\s*(?:CREATE|ALTER|DROP|PRINT|SET|GO|COMMIT|ROLLBACK|END|BEGIN|INSERT|UPDATE|DELETE|IF|ELSE|EXEC|EXECUTE|DECLARE|SELECT|WHILE|RETURN|RAISERROR|THROW|USE|TRUNCATE|MERGE|WITH)\b/i;

/** El texto con comentarios y textos entre comillas en espacios (mismo largo y mismos saltos de línea). */
function enmascarar(sql) {
  return sql.replace(/--[^\n]*|\/\*[\s\S]*?\*\/|'(?:[^']|'')*'|"(?:[^"]|"")*"|\[[^\]\n]*\]/g, (trozo) => (
    trozo.startsWith('[') ? trozo.replace(/[^\n]/g, 'x') : trozo.replace(/[^\n]/g, ' ')
  ));
}

/** Dónde termina el CREATE INDEX que empieza en `inicio`: tras su «;», o antes de la siguiente instrucción. */
function finDelIndice(mascara, inicio) {
  let profundidad = 0;
  for (let i = inicio; i < mascara.length; i += 1) {
    const letra = mascara[i];
    if (letra === '(') profundidad += 1;
    else if (letra === ')') profundidad = Math.max(0, profundidad - 1);
    else if (letra === ';' && profundidad === 0) return i + 1;
    else if (letra === '\n' && profundidad === 0 && SIGUIENTE_INSTRUCCION.test(mascara.slice(i + 1, i + 200))) {
      return i;
    }
  }
  return mascara.length;
}

/**
 * { tabla, indices, cantidad } con los índices fuera del script de la tabla, o null si no hay nada que mover.
 * `tabla`: el script sin los índices (sin dejar líneas en blanco de más). `indices`: uno debajo del otro.
 */
export function separarIndices(sql) {
  if (!sql) return null;
  const mascara = enmascarar(sql);
  if (!/\bCREATE\s+TABLE\s+(?!#)/i.test(mascara)) return null;

  const tramos = [];
  const patron = /\bCREATE\s+(?:UNIQUE\s+)?(?:CLUSTERED\s+|NONCLUSTERED\s+)?INDEX\b/gi;
  let encontrado;
  while ((encontrado = patron.exec(mascara)) !== null) {
    const fin = finDelIndice(mascara, patron.lastIndex);
    // Un índice de una tabla temporal es parte del script, no de la tabla nueva.
    if (/\bON\s+#/i.test(mascara.slice(encontrado.index, fin))) continue;
    tramos.push([encontrado.index, fin]);
    patron.lastIndex = fin;
  }
  if (!tramos.length) return null;

  const indices = tramos.map(([desde, hasta]) => sql.slice(desde, hasta).trim());
  // Se quita cada índice con la sangría de su línea y el resto de su última línea si queda en blanco.
  let tabla = '';
  let posicion = 0;
  for (const [desde, hasta] of tramos) {
    const inicioLinea = sql.lastIndexOf('\n', desde - 1) + 1;
    const corte = /^[ \t]*$/.test(sql.slice(inicioLinea, desde)) ? inicioLinea : desde;
    const resto = sql.slice(hasta).match(/^[ \t]*(?:\r?\n|$)/);
    tabla += sql.slice(posicion, corte);
    posicion = hasta + (resto ? resto[0].length : 0);
  }
  tabla += sql.slice(posicion);
  // Donde estaban los índices quedan varias líneas en blanco seguidas: se deja una sola.
  tabla = tabla.replace(/(\r?\n[ \t]*){3,}/g, '\n\n');

  return { tabla, indices: indices.join('\n\n'), cantidad: indices.length };
}

/** Los índices nuevos debajo de los que ya había en la cajita (sin borrar nada). */
export function agregarIndices(actuales, nuevos) {
  const antes = (actuales ?? '').trimEnd();
  return antes ? `${antes}\n\n${nuevos}` : nuevos;
}

export function avisoIndicesMovidos(cantidad) {
  return cantidad === 1
    ? 'Se movió 1 índice a la cajita Índices.'
    : `Se movieron ${cantidad} índices a la cajita Índices.`;
}
