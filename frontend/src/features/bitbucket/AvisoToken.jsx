import { useState } from 'react';
import { IconoCopiado, IconoCopiar, IconoEnchufe } from '../../components/Iconos';

const CORREO_DE_EJEMPLO = 'tucorreo@cajaica.pe';

/**
 * Aviso cuando la PC aún no tiene guardado el token de Bitbucket (opción 3 elegida el 29 nov.): banda lateral con
 * el enchufe, como las tarjetas de archivos, y el comando listo para copiar. No es un error: es un paso de una vez.
 */
export function AvisoToken({ comando, id }) {
  const [copiado, setCopiado] = useState(false);
  const [antes, despues] = comando.includes(CORREO_DE_EJEMPLO) ? comando.split(CORREO_DE_EJEMPLO) : [comando, null];

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(comando);
      setCopiado(true);
      setTimeout(() => setCopiado(false), 2000);
    } catch {
      setCopiado(false);
    }
  };

  return (
    <div id={id} className="bb-aviso-token" role="status">
      <span className="bb-aviso-token-banda" aria-hidden="true"><span><IconoEnchufe /></span></span>
      <div className="bb-aviso-token-cuerpo">
        <p className="bb-aviso-token-titulo">Falta conectar esta PC con Bitbucket</p>
        <p className="bb-aviso-token-texto">Es una sola vez. Pega este comando en PowerShell con tu correo.</p>
        <div className="bb-aviso-token-comando">
          <code>
            {antes}
            {despues !== null && <><mark>{CORREO_DE_EJEMPLO}</mark>{despues}</>}
          </code>
          <button type="button" onClick={copiar}>
            {copiado ? <IconoCopiado /> : <IconoCopiar />}
            {copiado ? 'Copiado' : 'Copiar'}
          </button>
        </div>
        <p className="bb-aviso-token-nota">Windows pedirá una contraseña: pega ahí tu token. No se mostrará en pantalla.</p>
      </div>
    </div>
  );
}
