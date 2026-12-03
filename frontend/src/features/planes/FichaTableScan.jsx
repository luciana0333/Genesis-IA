import { IconoAumentar, IconoBarras, IconoCopiar, IconoDisminuir, IconoLlave, IconoMira } from '../../components/Iconos';
import { useCapturaPlan } from './useCapturaPlan';

/*
 * Ficha del «Table Scan detectado» (opción H de la usuaria, 30 nov.): dos recuadros con el estilo de «Validar con
 * el DBA». Desde 1,000,000 filas solo se optimiza la consulta (crear la PK impactaría en la base); con menos,
 * todavía se puede evaluar la PK CLUSTERED. Cada tabla va en su bloque gris con su tamaño y su imagen del plan.
 */
const GRUPOS = [
  {
    id: 'grande',
    Icono: IconoBarras,
    rotulo: 'Tablas grandes · desde 1,000,000 filas',
    titulo: 'Optimizar la consulta',
    queHacer: 'Se recomienda optimizar la consulta para que aproveche los índices existentes y pueda hacer un Seek, '
      + 'ya que por su tamaño crear la PK CLUSTERED impactaría en la base.',
  },
  {
    id: 'pk',
    Icono: IconoLlave,
    rotulo: 'Tablas de menos de 1,000,000 filas',
    titulo: 'Evaluar la PK CLUSTERED',
    queHacer: 'Se recomienda evaluar agregar una PK CLUSTERED en la tabla, ya que según nuestras buenas prácticas '
      + 'toda tabla debe contar con una y facilita su búsqueda mediante índices.',
  },
];

const cifra = (valor) => (valor == null ? null : Math.round(valor).toLocaleString('en-US'));

/** Una tabla: su nombre, su tamaño (la consulta va solo en la imagen; usuaria, 30 nov.) y, al abrirla, su imagen del plan con Copiar imagen e Ir al plan. */
function BloqueTabla({ tabla, regla, sentencias, archivo, onIrAlPlan }) {
  const {
    hayImagen, captura, visible, estado, alVer, alCopiar, alIrAlPlan,
  } = useCapturaPlan({
    // La imagen lleva la tabla una sola vez, con todas las consultas donde se recorre (usuaria, 2 dic.).
    hallazgo: { regla, nodos: tabla.nodosImagen ?? tabla.nodos }, sentencias, archivo, onIrAlPlan,
  });
  const tamano = cifra(tabla.filasTabla);

  return (
    <li className="ts-bloque">
      <div className="ts-bloque-fila">
        <code className="ts-bloque-tabla">{tabla.tabla}</code>
        {tamano && <span className="ts-bloque-tamano"><b>{tamano}</b> filas</span>}
        {hayImagen && (
          <button type="button" className="ts-ver-imagen" aria-expanded={visible} onClick={alVer}>
            {visible ? 'Ocultar imagen' : 'Ver imagen'}
            {visible ? <IconoAumentar /> : <IconoDisminuir />}
          </button>
        )}
      </div>
      {visible && captura && (
        <div className="ts-imagen">
          <img className="captura-imagen" src={captura.url} width={captura.ancho} alt={`Captura del plan: ${tabla.tabla}`} />
          <div className="captura-acciones">
            <button type="button" className="captura-boton" onClick={alCopiar}><IconoCopiar />Copiar imagen</button>
            {alIrAlPlan && <button type="button" className="captura-boton" onClick={alIrAlPlan}><IconoMira />Ir al plan</button>}
            {estado && <span className="captura-estado" role="status">{estado}</span>}
          </div>
        </div>
      )}
    </li>
  );
}

export function FichaTableScan({ hallazgo, sentencias = [], archivo, onIrAlPlan }) {
  const { tablas } = hallazgo;
  const cantidad = tablas.reduce((suma, tabla) => suma + (tabla.nodos?.length || 1), 0);

  return (
    <div className="ts-ficha">
      <p className="finding-message">
        {cantidad === 1
          ? 'Se ha identificado un Table Scan dentro del procedimiento.'
          : `Se identificaron ${cantidad} Table Scan dentro del procedimiento.`}
      </p>
      {GRUPOS.map(({ id, Icono, rotulo, titulo, queHacer }) => {
        const delGrupo = tablas.filter((tabla) => (id === 'grande') === Boolean(tabla.grande));
        if (!delGrupo.length) return null;
        return (
          <section key={id} className={`poco-comun ts-grupo ${id}`} aria-label={titulo}>
            <header className="poco-comun-cabecera">
              <span className="poco-comun-icono" aria-hidden="true"><Icono /></span>
              <div className="poco-comun-textos">
                <span className="section-eyebrow">{rotulo}</span>
                <h5 className="poco-comun-titulo">{titulo}</h5>
              </div>
              <span className="poco-comun-cantidad">{delGrupo.length === 1 ? '1 tabla' : `${delGrupo.length} tablas`}</span>
            </header>
            <div className="ts-grupo-cuerpo">
              <p className="ts-grupo-que-hacer">{queHacer}</p>
              <ul className="ts-bloques">
                {delGrupo.map((tabla) => (
                  <BloqueTabla
                    key={tabla.tabla}
                    tabla={tabla}
                    regla={hallazgo.regla}
                    sentencias={sentencias}
                    archivo={archivo}
                    onIrAlPlan={onIrAlPlan}
                  />
                ))}
              </ul>
            </div>
          </section>
        );
      })}
    </div>
  );
}
