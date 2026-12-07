/**
 * «Comparación de columna numérica con texto» desde 4 comparaciones (usuaria, 7 dic.): Columna | Tipo | Se compara con.
 * El backend junta en una fila la misma columna comparada con varios textos ('99', '100'). Misma tabla que las demás
 * observaciones (COLLATE, tipos); la fila que se recorre con «Ver en el código» se resalta.
 */
export const esTablaNumeroConTexto = (hallazgo) => hallazgo.regla === 'COLUMNA_NUMERICA_CON_TEXTO'
  && (hallazgo.grupos?.length ?? 0) > 0 && hallazgo.grupos.every((grupo) => Array.isArray(grupo.valores));

export function TablaNumeroConTexto({ grupos, filaActiva = null }) {
  return (
    <table className="tabla-tipos tabla-collate tabla-numero-texto">
      <thead>
        <tr>
          <th scope="col">Columna</th>
          <th scope="col">Tipo</th>
          <th scope="col">Se compara con</th>
        </tr>
      </thead>
      <tbody>
        {grupos.map((grupo, indice) => (
          <tr
            key={`${grupo.nombre}-${grupo.tipo}`}
            className={`tabla-tipos-fila${indice % 2 ? ' alterna' : ''}${indice === filaActiva ? ' activa' : ''}`}
          >
            <td className="tabla-nombre"><code className="tabla-tipos-columna">{grupo.nombre}</code></td>
            <td className="tabla-detalle-texto">{grupo.tipo}</td>
            <td>
              <span className="tabla-numero-texto-valores">
                {grupo.valores.map((valor) => <mark key={valor} className="finding-token">{valor.replace(/^N?'|'$/g, '')}</mark>)}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
