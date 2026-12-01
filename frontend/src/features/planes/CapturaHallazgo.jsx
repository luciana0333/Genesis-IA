import { IconoCopiar, IconoImagen, IconoMira } from '../../components/Iconos';
import { useCapturaPlan } from './useCapturaPlan';

/**
 * Botones al pie de cada hallazgo del plan: ver la captura del operador (como la que se pega en el
 * informe), copiarla o ir al diagrama del plan, con la consulta elegida y su operador marcado.
 */
export function CapturaHallazgo({ hallazgo, sentencias = [], archivo, onIrAlPlan }) {
  const {
    hayImagen, captura, visible, estado, alVer, alVerTodos, alCopiar, alIrAlPlan,
  } = useCapturaPlan({ hallazgo, sentencias, archivo, onIrAlPlan });

  if (!hayImagen) return null;

  return (
    <div className="captura-hallazgo">
      <div className="captura-acciones">
        {/* Opción A elegida por la usuaria (13 nov.): el mismo estilo que «Ver en el código». */}
        <button type="button" className="captura-boton" onClick={alVer}>
          <IconoImagen />{visible ? 'Ocultar imagen' : 'Ver imagen del plan'}
        </button>
        <button type="button" className="captura-boton" onClick={alCopiar}><IconoCopiar />Copiar imagen</button>
        {alIrAlPlan && <button type="button" className="captura-boton" onClick={alIrAlPlan}><IconoMira />Ir al plan</button>}
        {estado && <span className="captura-estado" role="status">{estado}</span>}
      </div>
      {visible && captura && <img className="captura-imagen" src={captura.url} width={captura.ancho} alt={`Captura del plan: ${hallazgo.regla}`} />}
      {visible && captura?.restantes > 0 && (
        <button type="button" className="captura-mas" onClick={alVerTodos}>Ver {captura.restantes} más</button>
      )}
    </div>
  );
}
