/**
 * «IN con un solo valor» con varios casos (usuaria, 8 dic.: «mira que dijimos y sigue saliendo», PRB04 con 29 casos en
 * un párrafo): Columna | Cambiar | Valores. Una fila por columna y operador; la que se recorre con «Ver en el código» se
 * resalta. Misma tabla que las demás observaciones (número con texto, dato cortado).
 */
export const esTablaInUnValor = (hallazgo) => hallazgo.regla === 'IN_CON_UN_SOLO_VALOR'
  && (hallazgo.grupos?.length ?? 0) > 1 && hallazgo.grupos.every((grupo) => grupo.operador && Array.isArray(grupo.valores));

export function TablaInUnValor({ grupos, filaActiva = null }) {
  return (
    <table className="tabla-tipos tabla-collate tabla-numero-texto">
      <thead>
        <tr>
          <th scope="col">Columna</th>
          <th scope="col">Cambiar</th>
          <th scope="col">Valores</th>
        </tr>
      </thead>
      <tbody>
        {grupos.map((grupo, indice) => (
          <tr
            key={grupo.nombre}
            className={`tabla-tipos-fila${indice % 2 ? ' alterna' : ''}${indice === filaActiva ? ' activa' : ''}`}
          >
            <td className="tabla-nombre"><code className="tabla-tipos-columna">{grupo.nombre}</code></td>
            <td className="tabla-detalle-texto">{grupo.operador} por {grupo.cambiarPor}</td>
            <td>
              <span className="tabla-numero-texto-valores">
                {grupo.valores.map((valor) => <mark key={valor} className="finding-token">{valor}</mark>)}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
