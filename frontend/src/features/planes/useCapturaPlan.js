import { useEffect, useState } from 'react';

/**
 * Imagen de un hallazgo del plan (la que se pega en el informe): la arma al pedirla, la muestra u oculta,
 * la copia y lleva al diagrama con sus operadores marcados. La usan la ficha general (CapturaHallazgo) y cada
 * fila de la ficha del Table Scan (una imagen por tabla).
 */
export function useCapturaPlan({ hallazgo, sentencias = [], archivo, onIrAlPlan }) {
  const [captura, setCaptura] = useState(null);
  const [visible, setVisible] = useState(false);
  const [estado, setEstado] = useState('');
  const [todos, setTodos] = useState(false);

  // Un grupo por consulta, con sus operadores sin repetir (una observación puede abarcar varias consultas).
  const grupos = [...new Set((hallazgo.nodos ?? []).map((n) => n.consulta))]
    .map((consulta) => ({
      sentencia: sentencias.find((item) => item.numero === consulta),
      nodoIds: [...new Set(hallazgo.nodos.filter((n) => n.consulta === consulta).map((n) => n.nodo))],
      // Lo que se resalta en amarillo en cada operador (la conversión implícita; usuaria, 21 nov.).
      resaltes: Object.fromEntries(hallazgo.nodos
        .filter((n) => n.consulta === consulta && n.resaltar?.length).map((n) => [n.nodo, n.resaltar])),
    }))
    .filter((grupo) => grupo.sentencia && grupo.nodoIds.length);

  useEffect(() => () => {
    if (captura) URL.revokeObjectURL(captura.url);
  }, [captura]);

  const obtener = async (conTodos = todos) => {
    if (captura && conTodos === todos) return captura;
    // El generador (con react-dom/server) se carga solo al pedir la primera imagen.
    const { crearCapturaPlan } = await import('./capturaPlan');
    const nueva = await crearCapturaPlan({ grupos, archivo, regla: hallazgo.regla, todos: conTodos });
    setCaptura(nueva);
    setTodos(conTodos);
    return nueva;
  };

  const conAviso = (accion, texto) => async () => {
    try {
      await accion();
      if (texto) {
        setEstado(texto);
        setTimeout(() => setEstado(''), 1800);
      }
    } catch (error) {
      setEstado(error.message || 'No se pudo crear la imagen.');
    }
  };

  const alVer = conAviso(async () => {
    await obtener();
    setVisible((actual) => !actual);
  });

  // «Ver N más»: la imagen con todas las conversiones (de entrada solo van 3).
  const alVerTodos = conAviso(async () => {
    await obtener(true);
  });

  const alCopiar = conAviso(async () => {
    // El portapapeles recibe la promesa: así el navegador no pierde el permiso mientras se dibuja.
    const promesa = obtener().then((resultado) => resultado.blob);
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': promesa })]);
  }, 'Imagen copiada');

  // Lleva al diagrama de abajo: la primera consulta de la observación, con sus operadores marcados.
  const alIrAlPlan = onIrAlPlan && grupos.length
    ? () => onIrAlPlan({
      consulta: grupos[0].sentencia.numero, nodos: grupos[0].nodoIds, resaltes: grupos[0].resaltes, clave: Date.now(),
    })
    : null;

  return {
    hayImagen: grupos.length > 0, captura, visible, estado, alVer, alVerTodos, alCopiar, alIrAlPlan,
  };
}
