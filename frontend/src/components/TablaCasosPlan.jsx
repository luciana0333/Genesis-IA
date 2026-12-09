/**
 * Observaciones del plan con 4 casos o más (spill a TempDB, sobreestimación de memoria, lectura residual), en tabla
 * (usuaria, 8 dic., PRB04: «cuando son más de 3 deberían aplicar en tabla»). El backend manda las columnas y las
 * filas ya armadas en `casosTabla`; el mensaje sigue completo para «Copiar observación». Misma tabla que las demás.
 */
export const esTablaCasosPlan = (hallazgo) => (hallazgo.casosTabla?.filas?.length ?? 0) > 0
  && (hallazgo.casosTabla?.columnas?.length ?? 0) > 0;

// Cifras («2,071,770», «0 / 0», «150 MB», «—»): a la derecha y sin partirse, para compararlas de un vistazo.
const CIFRA = /^(?:—|[\d.,/\s]+(?:\s?[KMG]B)?)$/;

// «Index Scan (IX_6163)»: el operador arriba y el índice debajo, más chico (los nombres de índice son largos).
// Varias consultas («18,076 / 18,078 / 18,078»): una cifra por línea, en el mismo orden que «Consultas».
function Celda({ texto, operador }) {
  const partes = operador ? String(texto).match(/^(.+?) \((.+)\)$/) : null;
  if (!partes) {
    const cifras = String(texto).split(' / ');
    return cifras.length > 1 ? cifras.map((cifra, i) => <span key={i} className="tabla-casos-plan-linea">{cifra}</span>) : texto;
  }
  return (<><span>{partes[1]}</span><span className="tabla-casos-plan-indice">{partes[2]}</span></>);
}

export function TablaCasosPlan({ casosTabla }) {
  const { columnas, filas } = casosTabla;
  // «Consulta(s)» es un número de referencia, no una cifra que se compara: va a la izquierda, como un nombre.
  const deCifras = columnas.map((titulo, columna) => !titulo.startsWith('Consulta')
    && filas.every((fila) => CIFRA.test(String(fila[columna] ?? ''))));
  return (
    <table className="tabla-tipos tabla-casos-plan">
      <thead>
        <tr>
          {columnas.map((columna, indice) => (
            <th key={columna} scope="col" className={deCifras[indice] ? 'tabla-cifra' : undefined}>{columna}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {filas.map((fila, indice) => (
          <tr key={fila.join('|')} className={`tabla-tipos-fila${indice % 2 ? ' alterna' : ''}`}>
            {fila.map((celda, columna) => (
              columna === 0 && columnas[0] === 'Tabla'
                ? <td key={columnas[columna]} className="tabla-nombre"><code className="tabla-tipos-columna">{celda}</code></td>
                : <td key={columnas[columna]} className={deCifras[columna] ? 'tabla-cifra' : 'tabla-detalle-texto'}>
                  <Celda texto={celda} operador={columnas[columna] === 'Operador'} />
                </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
