import { renderToStaticMarkup } from 'react-dom/server';
import { Flecha, Nodo } from './DiagramaPlan';
import { COLUMNA, calcularPosiciones, filasDesviadas } from './geometriaPlan';
import { DefinicionesIconos } from './IconosPlan';
import { MAXIMO_CONVERSIONES, agruparCasos, etiquetaConsultas } from './agruparCasos';

/*
 * Captura de un hallazgo del plan, como la que se pega en el informe: un recorte
 * del diagrama alrededor del operador (enmarcado en verde) con el recuadro de
 * advertencias encima y los valores importantes resaltados en amarillo, igual
 * que el tooltip de SSMS / Plan Explorer. Se dibuja como SVG y se pasa a PNG.
 */

const FUENTE = '"Segoe UI", Tahoma, Arial, sans-serif';
const TAMANO = 12;
const ALTO_LINEA = 17;
const ANCHO_RECUADRO = 560;
const RELLENO = 10;
const ANCHO_RECORTE = COLUMNA * 5;
const ALTO_RECORTE = 150;
// Reglas cuya imagen es solo el cuadrito del operador, sin recuadro ni el resto del plan.
const REGLAS_COMPACTAS = new Set(['TABLE_SCAN_DETECTADO']);
const POR_FILA_COMPACTA = 4;
const ALTO_COMPACTO = 124; // del costo a la última línea del operador, sin la fila de abajo
const MAXIMO_COMPACTOS = 8;
const COMPACTO_RELLENO = 10; // aire entre el operador y el borde de su tarjeta
const COMPACTO_MARGEN = 18; // aire alrededor de las tarjetas
const ANCHO_MINIMO_COMPACTO = 300;
const ALTO_PESTANA = 26;
const SEPARACION = 18;
const MAXIMO_NODOS = 4;
// Tarjetas de la imagen (idea 2 de la usuaria, 25 nov.).
const TARJETA_MARGEN = 12;
const TARJETA_RELLENO = 10;
const TARJETA_CABECERA = 24;
const TARJETA_SEPARACION = 12;
const ESCALA = 2;

// Los mismos colores del diagrama (tema claro): la imagen no lee el CSS de la página.
const ESTILOS = `
  text { font-family: ${FUENTE}; }
  .plan-flecha polyline { stroke: #8fa2b2; }
  .plan-flecha polygon { fill: #8fa2b2; }
  .plan-filas { fill: #555555; font-size: 10.5px; }
  .plan-filas.desviada { fill: #c8102e; }
  .plan-costo { fill: #222222; font-size: 12px; font-weight: 700; }
  .plan-costo-pastilla rect { fill: #f58220; }
  .plan-costo-pastilla.alto rect { fill: #c8102e; }
  .plan-costo-pastilla text { fill: #ffffff; font-size: 11.5px; font-weight: 600; }
  .plan-icono-fondo { fill: #ffffff; }
  .plan-nodo.activo .plan-icono-fondo { stroke: #36c23a; stroke-width: 2.5; }
  .plan-alerta polygon { fill: #ffd200; stroke: #9c7a00; stroke-width: 1; }
  .plan-alerta text { fill: #3d2b00; font-size: 10px; font-weight: 800; }
  .plan-resaltado { fill: #ffef7a; }
  .plan-nombre { fill: #222222; font-size: 11.5px; }
  .plan-detalle { fill: #444444; font-size: 11px; }
`;

let contexto;
function medir(texto, negrita = false) {
  contexto ??= document.createElement('canvas').getContext('2d');
  contexto.font = `${negrita ? '700 ' : ''}${TAMANO}px ${FUENTE}`;
  return contexto.measureText(texto).width;
}

function escapar(texto) {
  return String(texto).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** Parte un texto en trozos normales y resaltados, y los acomoda en líneas del ancho dado. */
function acomodar(texto, resaltados, ancho) {
  const partes = resaltados.filter(Boolean);
  const patron = partes.length
    ? new RegExp(`(${partes.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`)
    : null;
  const trozos = (patron ? texto.split(patron) : [texto])
    .filter(Boolean)
    .flatMap((trozo) => {
      const resaltado = partes.includes(trozo);
      return trozo.split(/(?<= )/).map((palabra) => ({ texto: palabra, resaltado }));
    });

  const lineas = [[]];
  let usado = 0;
  for (const trozo of trozos) {
    let { texto: resto } = trozo;
    while (resto) {
      const espacio = ancho - usado;
      let pedazo = resto;
      // Una «palabra» más larga que la línea (p. ej. una expresión sin espacios) se corta por caracteres.
      while (medir(pedazo) > ancho && pedazo.length > 1) pedazo = pedazo.slice(0, -1);
      if (medir(pedazo) > espacio && usado > 0) {
        lineas.push([]);
        usado = 0;
        continue;
      }
      lineas.at(-1).push({ texto: pedazo, resaltado: trozo.resaltado, x: usado });
      usado += medir(pedazo);
      resto = resto.slice(pedazo.length);
    }
  }
  return lineas;
}

/** Contenido del recuadro: solo las advertencias que trae el XML del plan. */
const MAX_LINEAS_CODIGO = 8;

// Tipo de advertencia (del XML) que corresponde a cada regla: solo esa se resalta en su imagen.
const TIPOS_POR_REGLA = {
  CONVERSION_IMPLICITA_DETECTADA: ['conversion'],
  SPILL_TEMPDB_DETECTADO: ['spill'],
  MEMORIA_SOBREESTIMADA: ['memoria'],
  MEMORIA_SOBREESTIMADA_GENESIS: ['memoria'],
};

/** KB del XML como los muestra SSMS: «33 MB», «512 KB». */
function kbComoSsms(kb) {
  if (kb == null) return '?';
  return kb >= 1024 ? `${Math.round(kb / 1024).toLocaleString('en-US')} MB` : `${Math.round(kb).toLocaleString('en-US')} KB`;
}

/** Partes de primer nivel (fuera de paréntesis) de un texto separado por comas: cada [Expr] = … de Defined Values. */
function partesDePrimerNivel(texto) {
  const partes = [];
  let profundidad = 0;
  let inicio = 0;
  for (let i = 0; i < texto.length; i += 1) {
    if (texto[i] === '(') profundidad += 1;
    else if (texto[i] === ')') profundidad -= 1;
    else if (texto[i] === ',' && profundidad === 0) {
      partes.push(texto.slice(inicio, i).trim());
      inicio = i + 1;
    }
  }
  partes.push(texto.slice(inicio).trim());
  return partes.filter(Boolean);
}

/** Dónde está lo que señala la observación (la conversión implícita): solo las partes que lo contienen. */
function gruposResaltados(nodo) {
  const resaltar = nodo.resaltar ?? [];
  if (!resaltar.length) return [];
  return (nodo.predicados ?? [])
    .map((predicado) => {
      const partes = predicado.nombre === 'Defined Values' ? partesDePrimerNivel(predicado.texto) : [predicado.texto];
      const items = partes
        .filter((parte) => resaltar.some((texto) => parte.includes(texto)))
        .map((parte) => ({ texto: parte, resaltados: resaltar }));
      return { titulo: `${predicado.nombre}:`, items };
    })
    .filter((grupo) => grupo.items.length);
}

function contenidoRecuadro(nodo, regla, sentencia) {
  // En la regla de tiempo el recuadro muestra el bloque y sus tiempos, no las advertencias.
  if (regla === 'TIEMPO_EJECUCION_SUPERADO') {
    const ms = (valor) => (valor == null ? '' : `${Math.round(valor).toLocaleString('en-US')} ms`);
    const lineas = (sentencia?.codigo ?? '').split('\n').filter((linea) => linea.trim());
    const codigo = lineas.slice(0, MAX_LINEAS_CODIGO).map((linea) => ({ texto: linea, resaltados: [] }));
    if (lineas.length > MAX_LINEAS_CODIGO) codigo.push({ texto: '…', resaltados: [] });
    return [
      {
        titulo: 'QueryTimeStats:',
        items: [
          { texto: `Elapsed Time: ${ms(sentencia?.duracionMs)}`, resaltados: [ms(sentencia?.duracionMs)] },
          { texto: `CPU Time: ${ms(sentencia?.cpuMs)}`, resaltados: [] },
        ],
      },
      { titulo: 'Statement:', items: codigo },
    ];
  }
  // Todas las advertencias del XML se muestran, pero solo se resalta la de la regla de la observación.
  const propias = TIPOS_POR_REGLA[regla];
  const items = nodo.advertencias.map((a) => (!propias || propias.includes(a.tipo) ? a : { ...a, resaltados: [] }));
  const grupos = items.length ? [{ titulo: 'Warnings:', items }] : [];
  // Riesgos de Genesis (conversión implícita sin alerta de SQL Server): el texto del operador donde aparece,
  // con la conversión resaltada en amarillo (usuaria, 21 nov.).
  grupos.push(...gruposResaltados(nodo));
  // Sobreestimación de memoria sin la alerta Excessive Grant en el XML: se muestra la memoria de la consulta
  // (MemoryGrantInfo), que es de donde sale la observación, para que la imagen la respalde.
  const memoria = sentencia?.memoria;
  if (regla.startsWith('MEMORIA_SOBREESTIMADA') && !nodo.advertencias.some((a) => a.tipo === 'memoria') && memoria?.concedida != null) {
    const valores = [memoria.solicitada, memoria.concedida, memoria.usada].map((kb) => `(${kbComoSsms(kb)})`);
    grupos.push({
      titulo: 'Memory Grant Info:',
      items: [{ texto: `Requested ${valores[0]}, Granted ${valores[1]}, Max Used ${valores[2]}`, resaltados: valores }],
    });
  }
  // Lectura residual: con el mismo aviso que muestra Plan Explorer (datos del XML: ActualRowsRead y ActualRows).
  if (regla === 'LECTURA_RESIDUAL_ELEVADA' && nodo.filasLeidas != null) {
    const leidas = Math.round(nodo.filasLeidas).toLocaleString('en-US');
    const devueltas = Math.round(nodo.filasReales ?? 0).toLocaleString('en-US');
    const filtro = (nodo.predicados ?? []).find((p) => p.nombre === 'Predicate');
    grupos.push({
      titulo: grupos.length ? null : 'Warnings:',
      items: [
        {
          texto: `Operation caused residual I/O. The actual number of rows read was ${leidas}, but the number of rows returned was ${devueltas}.`,
          resaltados: [leidas, devueltas],
        },
        ...(filtro ? [{ texto: `Predicate: ${filtro.texto}`, resaltados: [] }] : []),
      ],
    });
  }
  // Lectura completa de tabla: el Scan muestra lo que lee y lo que devuelve.
  if (regla === 'LECTURA_COMPLETA_TABLA' && nodo.filasReales != null) {
    const cifra = (valor) => Math.round(valor).toLocaleString('en-US');
    const items = [];
    if (nodo.filasLeidas != null) {
      items.push({ texto: `Actual Number of Rows Read: ${cifra(nodo.filasLeidas)}`, resaltados: [cifra(nodo.filasLeidas)] });
    }
    items.push({ texto: `Actual Number of Rows: ${cifra(nodo.filasReales)}`, resaltados: [cifra(nodo.filasReales)] });
    grupos.push({ titulo: grupos.length ? null : 'Rows:', items });
  }
  return grupos;
}

/** Recuadro de advertencias en SVG, dibujado desde (0, 0); devuelve su marcado, ancho y alto. */
function recuadro(nodo, regla, sentencia) {
  const x = 0;
  const y = 0;
  const anchoTexto = ANCHO_RECUADRO - RELLENO * 2;
  const filas = [];
  for (const grupo of contenidoRecuadro(nodo, regla, sentencia)) {
    if (grupo.titulo) filas.push({ tipo: 'grupo', texto: grupo.titulo });
    for (const item of grupo.items) {
      for (const linea of acomodar(item.texto, item.resaltados ?? [], anchoTexto)) filas.push({ tipo: 'linea', linea });
    }
  }
  const alto = RELLENO * 2 + filas.length * ALTO_LINEA;
  // Tan ancho como su línea más larga: un recuadro corto tapa menos el diagrama.
  const anchoLinea = (fila) => (fila.tipo === 'linea'
    ? Math.max(0, ...fila.linea.map((trozo) => trozo.x + medir(trozo.texto.trimEnd())))
    : medir(fila.texto, true));
  const ancho = Math.min(ANCHO_RECUADRO, Math.ceil(Math.max(...filas.map(anchoLinea))) + RELLENO * 2);
  let marcado = `<rect x="${x}" y="${y}" width="${ancho}" height="${alto}" fill="#f4f7fa" stroke="#8fa3b5"/>`;
  filas.forEach((fila, indice) => {
    const base = y + RELLENO + indice * ALTO_LINEA + 12;
    if (fila.tipo === 'grupo') {
      marcado += `<text x="${x + RELLENO}" y="${base}" font-size="${TAMANO}" font-weight="700" fill="#c4000c">${escapar(fila.texto)}</text>`;
    } else {
      // Cada tramo resaltado seguido de la línea es una sola pastilla: amarillo suave, esquinas redondeadas y un
      // borde inferior más intenso, como un resaltador (usuaria, 21 nov.: «más estético»).
      let tramo = null;
      const cerrarTramo = () => {
        if (!tramo) return;
        const ancho = tramo.fin - tramo.inicio + 6;
        // Relleno amarillo bajito y contorno amarillo más oscuro (usuaria, 21 nov.).
        marcado += `<rect x="${tramo.inicio - 3}" y="${base - 12.5}" width="${ancho}" height="16.5" rx="3.5" `
          + 'fill="#fff8d9" stroke="#e0ad1f" stroke-width="1"/>';
        tramo = null;
      };
      fila.linea.forEach((trozo) => {
        const tx = x + RELLENO + trozo.x;
        if (trozo.resaltado && trozo.texto.trim()) {
          const fin = tx + medir(trozo.texto.trimEnd());
          tramo = tramo ? { ...tramo, fin } : { inicio: tx, fin };
        } else if (trozo.texto.trim()) {
          cerrarTramo();
        }
      });
      cerrarTramo();
      fila.linea.forEach((trozo) => {
        const tx = x + RELLENO + trozo.x;
        const color = trozo.resaltado ? '#4a3800' : '#1d1d24';
        marcado += `<text x="${tx}" y="${base}" font-size="${TAMANO}" fill="${color}" xml:space="preserve">${escapar(trozo.texto)}</text>`;
      });
    }
  });
  return { marcado, ancho, alto };
}

/**
 * Ancho del cuadrito compacto: el de una columna del diagrama o, si el nombre de la tabla o del índice es más
 * largo, lo que haga falta para leerlo completo.
 */
function anchoCompacto(nodo) {
  const textos = [
    nodo.padre === null ? nodo.fisica.toUpperCase() : nodo.fisica,
    nodo.logica && nodo.logica !== nodo.fisica ? `(${nodo.logica})` : '',
    nodo.objeto || '',
    nodo.indice || '',
  ];
  return Math.max(COLUMNA, Math.ceil(Math.max(...textos.map((texto) => medir(texto))) + 28));
}

/** Recorte del diagrama alrededor de un operador, con el recuadro encima. */
function bloque(sentencia, nodo, posiciones, ancho, y, regla, x = 0) {
  const compacto = REGLAS_COMPACTAS.has(regla);
  const anchoRecorte = compacto ? anchoCompacto(nodo) : ANCHO_RECORTE;
  const objetivo = posiciones.get(nodo.id);
  const maximo = Math.max(...sentencia.nodos.map((n) => n.costoPct), 0);
  const filasDe = (n) => n.filasReales ?? n.filasEstimadas;
  const filasMaximas = Math.max(...sentencia.nodos.map((n) => filasDe(n) ?? 0), 1);
  const recorteX = compacto
    ? objetivo.x - anchoRecorte / 2
    : Math.max(0, Math.min(objetivo.x - COLUMNA * 1.5, ancho - ANCHO_RECORTE));
  // Compacto: solo el operador marcado y sus flechas (al ensancharse no asoman los operadores vecinos).
  const visibles = compacto ? sentencia.nodos.filter((n) => n.id === nodo.id) : sentencia.nodos;
  const flechas = sentencia.nodos.filter((n) => n.padre !== null
    && (!compacto || n.id === nodo.id || n.padre === nodo.id));
  const altoRecorte = compacto ? ALTO_COMPACTO : ALTO_RECORTE;
  const recorteY = objetivo.y - (compacto ? 48 : 58);

  const diagrama = renderToStaticMarkup(
    <g>
      <DefinicionesIconos />
      {flechas.map((n) => (
        <Flecha key={`f-${n.id}`} desde={posiciones.get(n.id)} hasta={posiciones.get(n.padre)} filas={filasDe(n)} filasMaximas={filasMaximas} desviada={filasDesviadas(n)} />
      ))}
      {visibles.map((n) => (
        <Nodo
          key={n.id}
          nodo={n}
          posicion={posiciones.get(n.id)}
          maximo={maximo}
          activo={n.id === nodo.id}
          marcado={n.id === nodo.id}
          completo={n.id === nodo.id}
          soloMarcado
          onEntrar={() => {}}
          onSalir={() => {}}
        />
      ))}
    </g>,
  );

  // El recuadro sale a la derecha del operador; si no entra en el recorte, a su izquierda.
  const xOperador = objetivo.x - recorteX;
  // Sin advertencias en el XML no hay recuadro: solo el operador marcado.
  const conRecuadro = !compacto && contenidoRecuadro(nodo, regla, sentencia).length > 0;
  const { marcado: contenidoRecuadroSvg, ancho: anchoRecuadro, alto } = conRecuadro
    ? recuadro(nodo, regla, sentencia)
    : { marcado: '', ancho: 0, alto: 0 };
  // A la derecha del operador (la imagen se ensancha un poco si hace falta); a su
  // izquierda solo si ahí entra completo, para no tapar el operador ni su costo.
  const aLaDerecha = xOperador + 30;
  const aLaIzquierda = xOperador - 30 - anchoRecuadro;
  const xRecuadro = aLaDerecha + anchoRecuadro <= ANCHO_RECORTE + 160 || aLaIzquierda < 4 ? aLaDerecha : aLaIzquierda;
  const marcadoRecuadro = conRecuadro ? `<g transform="translate(${xRecuadro} ${y + 4})">${contenidoRecuadroSvg}</g>` : '';
  const yDiagrama = y + Math.max(alto - 40, 0);
  const anchoBloque = compacto ? anchoRecorte : Math.max(ANCHO_RECORTE, xRecuadro + anchoRecuadro + 8);
  // Compacto: sin marco propio; va dentro de su tarjeta (la dibuja crearCapturaPlan).
  const marco = compacto ? ''
    : `<rect x="${x + 0.5}" y="${yDiagrama + 0.5}" width="${anchoBloque - 1}" height="${altoRecorte - 1}" fill="none" stroke="#c9d3dc"/>`;
  const marcado = `
    <svg x="${x}" y="${yDiagrama}" width="${anchoRecorte}" height="${altoRecorte}"
         viewBox="${recorteX} ${recorteY} ${anchoRecorte} ${altoRecorte}">${diagrama}</svg>
    ${marco}
    ${marcadoRecuadro}`;
  return { marcado, alto: yDiagrama - y + altoRecorte, ancho: anchoBloque };
}

/**
 * Arma la imagen PNG de los operadores de un hallazgo (hasta 4, uno debajo de otro; conversiones: hasta 3
 * distintas, salvo con todos = true).
 * grupos: [{ sentencia, nodoIds }], uno por consulta; si son varias, cada recorte lleva su etiqueta.
 * Devuelve { blob, url, ancho }.
 */
export async function crearCapturaPlan({ grupos, archivo, regla, todos = false }) {
  // La misma conversión en varias consultas va una sola vez, con todas sus consultas en la etiqueta.
  const agrupados = agruparCasos(grupos
    .flatMap(({ sentencia, nodoIds, resaltes }) => nodoIds
      .map((id) => sentencia.nodos.find((n) => n.id === id))
      .filter(Boolean)
      .map((nodo) => (resaltes?.[nodo.id] ? { ...nodo, resaltar: resaltes[nodo.id] } : nodo))
      .map((nodo) => ({ sentencia, nodo }))), regla);
  const conversiones = agrupados.some((c) => c.nodo.resaltar?.length);
  const limite = REGLAS_COMPACTAS.has(regla) ? MAXIMO_COMPACTOS : conversiones ? MAXIMO_CONVERSIONES : MAXIMO_NODOS;
  const casos = todos ? agrupados : agrupados.slice(0, limite);
  if (!casos.length) throw new Error('No se encontró el operador en el diagrama.');
  const compacto = REGLAS_COMPACTAS.has(regla);

  const geometrias = new Map();
  const posicionesDe = (sentencia) => {
    if (!geometrias.has(sentencia.numero)) geometrias.set(sentencia.numero, calcularPosiciones(sentencia.nodos));
    return geometrias.get(sentencia.numero);
  };
  const consultas = [...new Set(casos.flatMap((c) => c.consultas))].sort((a, b) => a - b);
  const nombreArchivo = archivo || 'plan.sqlplan';
  let bloques;
  let anchoTotal;
  let altoTotal;
  let fondo;
  let detalleConsultas = '';

  if (compacto) {
    // Table Scan (usuaria, 30 nov.: «más bonitas, centradas»): cada operador en su tarjeta blanca con sombra suave,
    // en filas de 4, y las filas centradas en la imagen. Si son varias consultas, cada tarjeta lleva la suya encima.
    // Las consultas van en la pestaña, junto al archivo, como en las demás observaciones («plan.sqlplan ·
    // Consultas 1, 2 y 3»; usuaria, 3 dic.). Solo si las tarjetas tienen consultas distintas va cada una encima.
    const porTarjeta = new Set(casos.map((c) => etiquetaConsultas(c.consultas)));
    const enLaPestana = porTarjeta.size === 1;
    if (enLaPestana) detalleConsultas = ` · ${[...porTarjeta][0]}`;
    const etiquetaAlto = enLaPestana ? 0 : 20;
    const relleno = COMPACTO_RELLENO;
    const dibujados = casos.map(({ sentencia, nodo, consultas: suyas }) => {
      const { posiciones, ancho } = posicionesDe(sentencia);
      return { suyas, ...bloque(sentencia, nodo, posiciones, ancho, 0, regla) };
    });
    const filas = [];
    dibujados.forEach((d, indice) => {
      if (indice % POR_FILA_COMPACTA === 0) filas.push([]);
      filas.at(-1).push(d);
    });
    const anchoTarjeta = (d) => d.ancho + relleno * 2;
    const anchoFila = (fila) => fila.reduce((suma, d) => suma + anchoTarjeta(d), 0) + SEPARACION * (fila.length - 1);
    const anchoContenido = Math.max(...filas.map(anchoFila));
    anchoTotal = Math.max(anchoContenido + COMPACTO_MARGEN * 2, medir(nombreArchivo + detalleConsultas) + 44, ANCHO_MINIMO_COMPACTO);
    const altoTarjeta = ALTO_COMPACTO + relleno * 2;
    const tarjetas = [];
    bloques = filas.flatMap((fila, numeroFila) => {
      let x = (anchoTotal - anchoFila(fila)) / 2;
      const y = ALTO_PESTANA + COMPACTO_MARGEN + numeroFila * (etiquetaAlto + altoTarjeta + SEPARACION);
      return fila.map(({ suyas, marcado, ancho }) => {
        const etiqueta = !enLaPestana
          ? `<text x="${x + 2}" y="${y + 12}" font-size="${TAMANO}" font-weight="700" fill="#4a4a55">${etiquetaConsultas(suyas)}</text>`
          : '';
        tarjetas.push(`<rect x="${x}" y="${y + etiquetaAlto}" width="${ancho + relleno * 2}" height="${altoTarjeta}" rx="6"
          fill="#ffffff" stroke="#e4e7ee" filter="url(#sombra)"/>`);
        const contenido = `<g transform="translate(${x + relleno} ${y + etiquetaAlto + relleno})">${marcado}</g>`;
        x += ancho + relleno * 2 + SEPARACION;
        return etiqueta + contenido;
      });
    });
    altoTotal = ALTO_PESTANA + COMPACTO_MARGEN * 2 + filas.length * (etiquetaAlto + altoTarjeta) + (filas.length - 1) * SEPARACION;
    fondo = `<defs><filter id="sombra" x="-10%" y="-10%" width="120%" height="130%">
        <feDropShadow dx="0" dy="2" stdDeviation="3.5" flood-color="#111827" flood-opacity="0.10"/></filter></defs>
      ${tarjetas.join('')}`; // fondo blanco, igual que las demás capturas (usuaria, 30 nov.)
  } else {
    // Idea 2 elegida por la usuaria (25 nov.): cada recorte en una tarjeta blanca con sombra suave, con su cabecera
    // gris redondeada («Consulta 12», «Consultas 16 y 17») y el número «01» en cursiva; la pestaña lleva solo el archivo.
    // Fondo blanco entre las tarjetas (usuaria, 25 nov.).
    const dibujados = casos.map(({ sentencia, nodo, consultas: suyas }) => {
      const { posiciones, ancho } = posicionesDe(sentencia);
      return { suyas, ...bloque(sentencia, nodo, posiciones, ancho, 0, regla) };
    });
    const anchoTarjeta = Math.max(ANCHO_RECORTE, ...dibujados.map((d) => d.ancho)) + TARJETA_RELLENO * 2;
    anchoTotal = anchoTarjeta + TARJETA_MARGEN * 2;
    let y = ALTO_PESTANA + TARJETA_MARGEN;
    const tarjetas = [];
    const x0 = TARJETA_MARGEN;
    const radio = 6;
    bloques = dibujados.map(({ suyas, marcado, alto }, indice) => {
      const altoTarjeta = TARJETA_CABECERA + TARJETA_RELLENO + alto + TARJETA_RELLENO;
      const x1 = x0 + anchoTarjeta;
      const yCab = y + TARJETA_CABECERA;
      tarjetas.push(`<rect x="${x0}" y="${y}" width="${anchoTarjeta}" height="${altoTarjeta}" rx="${radio}"
        fill="#ffffff" stroke="#e4e7ee" filter="url(#sombra)"/>
        <path d="M${x0 + 0.5} ${yCab} V${y + radio} Q${x0 + 0.5} ${y + 0.5} ${x0 + radio} ${y + 0.5} H${x1 - radio}
          Q${x1 - 0.5} ${y + 0.5} ${x1 - 0.5} ${y + radio} V${yCab} Z" fill="#f1f1f4"/>`);
      const yTexto = y + TARJETA_CABECERA / 2 + 4;
      const cabecera = `<text x="${x0 + TARJETA_RELLENO}" y="${yTexto}" font-size="11" font-weight="700" fill="#1f2430">${escapar(etiquetaConsultas(suyas))}</text>
        <text x="${x1 - TARJETA_RELLENO}" y="${yTexto + 0.5}" text-anchor="end" font-size="12.5" font-weight="600" font-style="italic"
          fill="#b0b3bd">${String(indice + 1).padStart(2, '0')}</text>`;
      const contenido = `<g transform="translate(${x0 + TARJETA_RELLENO} ${yCab + TARJETA_RELLENO})">${marcado}</g>`;
      y += altoTarjeta + TARJETA_SEPARACION;
      return cabecera + contenido;
    });
    altoTotal = y - TARJETA_SEPARACION + TARJETA_MARGEN;
    fondo = `<defs><filter id="sombra" x="-5%" y="-10%" width="110%" height="130%">
        <feDropShadow dx="0" dy="2" stdDeviation="3.5" flood-color="#111827" flood-opacity="0.10"/></filter></defs>
      ${tarjetas.join('')}`;
  }
  // La imagen nunca es más angosta que su pestaña (un solo cuadrito compacto es estrecho).
  anchoTotal = Math.max(anchoTotal, medir(nombreArchivo + detalleConsultas) + 44);

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${anchoTotal * ESCALA}" height="${altoTotal * ESCALA}"
      viewBox="0 0 ${anchoTotal} ${altoTotal}">
    <style>${ESTILOS}</style>
    <rect width="100%" height="100%" fill="#ffffff"/>
    <rect x="0" y="0" width="${anchoTotal}" height="${ALTO_PESTANA}" fill="#e6e6ea"/>
    <line x1="0" y1="${ALTO_PESTANA - 0.5}" x2="${anchoTotal}" y2="${ALTO_PESTANA - 0.5}" stroke="#c9c9cf"/>
    <path d="M13.5 6.5h6l3.5 3.5v9.5h-9.5z M19.5 6.5v3.5h3.5" fill="none" stroke="#5a5a64" stroke-width="1.1" stroke-linejoin="round"/>
    <text x="30" y="17.5" font-size="${TAMANO}" fill="#33333b" xml:space="preserve">${escapar(nombreArchivo)}<tspan fill="#74747e">${escapar(detalleConsultas)}</tspan></text>
    ${fondo}
    ${bloques.join('')}
  </svg>`;

  const imagen = new Image();
  imagen.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  await imagen.decode();
  const lienzo = document.createElement('canvas');
  lienzo.width = anchoTotal * ESCALA;
  lienzo.height = altoTotal * ESCALA;
  lienzo.getContext('2d').drawImage(imagen, 0, 0);
  const blob = await new Promise((resolver, rechazar) => {
    lienzo.toBlob((resultado) => (resultado ? resolver(resultado) : rechazar(new Error('No se pudo crear la imagen.'))), 'image/png');
  });
  // ancho: tamaño real en pantalla (la imagen se genera al doble para que se vea nítida al pegarla).
  // restantes: recortes que no entraron (se ven con «Ver N más»).
  return { blob, url: URL.createObjectURL(blob), ancho: anchoTotal, restantes: agrupados.length - casos.length };
}
