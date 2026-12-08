import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PanelHallazgos } from './PanelHallazgos';

const TEXTOS = { cargando: '', sinHallazgos: '', tituloError: '', inicialTitulo: '', pasos: [] };

const PRACTICA = {
  regla: 'TRANSACCION_SIN_COMMIT', severidad: 'alto', linea: 7,
  mensaje: 'Se detectó una transacción abierta con BEGIN TRANSACTION pero ningún COMMIT. Se recomienda confirmarla.',
};
const SUGERENCIA = {
  regla: 'TOP_SIN_ORDER_BY', severidad: 'medio', linea: 31,
  mensaje: 'Se identificó un TOP 1 sin ORDER BY. Se recomienda añadir un ORDER BY.',
};
const SINTAXIS = {
  regla: 'ERROR_SINTAXIS', severidad: 'critico', linea: 10,
  mensaje: "Se identificó un error de sintaxis en la línea 10, columna 25: Sintaxis incorrecta cerca de ','. Corregir la estructura.",
};

function panel(props) {
  return <PanelHallazgos titulo="Hallazgos del procedimiento" estado="listo" textos={TEXTOS} hallazgos={[PRACTICA]} {...props} />;
}

const titulosFichas = () => screen.queryAllByRole('heading', { level: 4 }).map((h) => h.textContent);

describe('PanelHallazgos · pestañas «Buenas prácticas» y «Validador SQL Server»', () => {
  it('sin validador el panel es el de siempre (sin pestañas ni aviso)', () => {
    render(panel({}));
    expect(screen.queryByRole('tablist', { name: 'Origen de las observaciones' })).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(titulosFichas()).toEqual(['Transacción sin COMMIT']);
    expect(document.querySelector('.tablero-lateral')).not.toHaveClass('origen-validador');
  });

  it('con validador separa cada origen, con su cantidad y su color en la columna', async () => {
    const usuario = userEvent.setup();
    render(panel({ validacion: { disponible: true, alcance: 'completo', hallazgos: [SUGERENCIA] } }));

    const pestanas = within(screen.getByRole('tablist', { name: 'Origen de las observaciones' })).getAllByRole('tab');
    expect(pestanas.map((p) => p.textContent)).toEqual([
      'Buenas prácticasEstándares y reglas de CAJA ICA01', 'Validador SQL ServerLector oficial de SQL Server01',
    ]);
    // Empieza en buenas prácticas: solo sus fichas, columna roja.
    expect(pestanas[0]).toHaveAttribute('aria-selected', 'true');
    expect(titulosFichas()).toEqual(['Transacción sin COMMIT']);
    expect(document.querySelector('.tablero-lateral')).not.toHaveClass('origen-validador');

    await usuario.click(pestanas[1]);
    expect(titulosFichas()).toEqual(['TOP sin ORDER BY']);
    expect(document.querySelector('.tablero-lateral')).toHaveClass('origen-validador');
    expect(screen.queryByText(/solo lo que haría fallar el script/)).not.toBeInTheDocument();
  });

  it('lo que impide ejecutar se avisa arriba en cualquier pestaña y lleva al validador', async () => {
    const usuario = userEvent.setup();
    render(panel({ validacion: { disponible: true, alcance: 'completo', hallazgos: [SINTAXIS, SUGERENCIA] } }));

    const aviso = screen.getByRole('alert');
    expect(aviso).toHaveTextContent('No se puede crear');
    // El título es el error real, no un texto general (usuaria, 23 nov.).
    expect(aviso.querySelector('.aviso-bloqueo-titulo')).toHaveTextContent("Sintaxis incorrecta cerca de ','");
    expect(aviso).toHaveTextContent('Línea 10 · corregirlo primero');
    expect(titulosFichas()).toEqual(['Transacción sin COMMIT']);
    await usuario.click(within(aviso).getByRole('button', { name: 'Ver en el validador' }));
    expect(titulosFichas()).toEqual(['Error de sintaxis', 'TOP sin ORDER BY']);
    // Ya en el validador, el aviso sigue pero sin el botón.
    expect(within(screen.getByRole('alert')).queryByRole('button')).not.toBeInTheDocument();
  });

  it('un crítico que se crea pero falla al ejecutarse no dice «No se puede crear» (usuaria, 7 dic.)', () => {
    const textoMasNumero = {
      regla: 'TEXTO_MAS_NUMERO', severidad: 'critico', linea: 70,
      mensaje: "Se identificó que se une un texto con un valor numérico sin convertirlo ('x: ' + ERROR_LINE()). "
        + 'Se recomienda convertir el valor numérico con CAST(… AS VARCHAR(n)) o usar CONCAT.',
    };
    render(panel({ validacion: { disponible: true, alcance: 'completo', hallazgos: [textoMasNumero] } }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('«Dato que se corta» con varios casos va en tabla (usuaria, 7 dic.)', async () => {
    const usuario = userEvent.setup();
    const datoCortado = {
      regla: 'DATO_CORTADO_EN_VARIABLE', severidad: 'alto', linea: 109, lineas: [109, 110],
      mensaje: 'Se identificaron 2 datos que pueden cortarse al guardarse en una variable más chica: la columna '
        + 'nConsEquivalente de @CATALOGOS (VARCHAR(4000)) en @cCodigoTipoRol (VARCHAR(3)) y la columna nConsEquivalente '
        + 'de @CATALOGOS (VARCHAR(4000)) en @cCodigoFuente (VARCHAR(3)). Se recomienda validar que cada dato no supere '
        + 'el tamaño de su variable, ya que si lo supera SQL Server lo corta sin mostrar error.',
      grupos: [
        { nombre: '@CATALOGOS.nConsEquivalente → @cCodigoTipoRol', tipo: 'Dato', origen: '@CATALOGOS.nConsEquivalente', variable: '@cCodigoTipoRol', tipoOrigen: 'VARCHAR(4000)', tipoVariable: 'VARCHAR(3)', lineas: [109] },
        { nombre: '@CATALOGOS.nConsEquivalente → @cCodigoFuente', tipo: 'Dato', origen: '@CATALOGOS.nConsEquivalente', variable: '@cCodigoFuente', tipoOrigen: 'VARCHAR(4000)', tipoVariable: 'VARCHAR(3)', lineas: [110] },
      ],
    };
    render(panel({ validacion: { disponible: true, alcance: 'completo', hallazgos: [datoCortado] } }));
    await usuario.click(screen.getByRole('tab', { name: /Validador SQL Server/ }));
    const tabla = screen.getByRole('table');
    expect(within(tabla).getAllByRole('columnheader').map((c) => c.textContent)).toEqual(['Dato de origen', 'Se guarda en', 'Tamaño']);
    expect(within(tabla).getAllByRole('row').slice(1).map((f) => f.textContent)).toEqual([
      '@CATALOGOS.nConsEquivalente@cCodigoTipoRolVARCHAR(4000) → VARCHAR(3)',
      '@CATALOGOS.nConsEquivalente@cCodigoFuenteVARCHAR(4000) → VARCHAR(3)',
    ]);
    expect(screen.getByText('Se identificaron 2 datos que pueden cortarse al guardarse en una variable más chica:')).toBeInTheDocument();
    expect(screen.getByText('2 casos')).toBeInTheDocument();
  });

  it('cuenta los errores que impiden ejecutar', () => {
    render(panel({ validacion: { disponible: true, alcance: 'completo', hallazgos: [SINTAXIS, { ...SINTAXIS, linea: 20 }, { ...SINTAXIS, linea: 30 }] } }));
    expect(screen.getByRole('alert')).toHaveTextContent('Línea 10 · y 2 errores más · corregirlo primero');
  });

  it('el título del aviso es el error real, o el nombre de la regla si no se reconoce', () => {
    const casos = [
      ["Se identificó que falta abrir el comentario del encabezado (/*): el texto «PROCEDIMIENTO : x» de la línea 1 queda fuera.",
        'Falta abrir el comentario del encabezado (/*)'],
      ['Se identificó que el código termina sin cerrar un paréntesis. Se recomienda revisar cada paréntesis.',
        'El código termina sin cerrar un paréntesis'],
      ["Se identificó un error de sintaxis en la columna 1: Sintaxis incorrecta cerca de 'PROCEDIMIENTO'. Corregir la estructura.",
        "Sintaxis incorrecta cerca de 'PROCEDIMIENTO'"],
      ['Se identificó que sobra un punto y coma (;) después del nombre del procedimiento: «CREATE PROCEDURE x.PA_Y;» (línea 1). Retirarlo, ya que…',
        'Sobra un punto y coma (;) después del nombre del procedimiento'],
      ['Se identificó que falta una coma entre los parámetros: «@a INT» (línea 2) no termina en coma antes de «@b INT». Agregar…',
        'Falta una coma entre los parámetros'],
      ['Se identificó un error de sintaxis cerca de «dbo»: «SELECT a.n FORM dbo.T a» (línea 3). Revisar esa parte…',
        'Error de sintaxis cerca de «dbo»'],
      ['Texto que no sigue el formato.', 'Error de sintaxis'],
    ];
    for (const [mensaje, esperado] of casos) {
      const { unmount } = render(panel({ validacion: { disponible: true, alcance: 'completo', hallazgos: [{ ...SINTAXIS, mensaje }] } }));
      expect(screen.getByRole('alert').querySelector('.aviso-bloqueo-titulo')).toHaveTextContent(esperado);
      unmount();
    }
  });

  it('sin observaciones del validador lo dice, y en Tablas y Diccionarios explica el alcance', async () => {
    const usuario = userEvent.setup();
    render(panel({ validacion: { disponible: true, alcance: 'estructura', hallazgos: [] } }));
    await usuario.click(screen.getByRole('tab', { name: /Validador SQL Server/ }));
    expect(screen.getByText('Sin observaciones de SQL Server')).toBeInTheDocument();
    expect(screen.getByText(/solo lo que haría fallar el script/)).toBeInTheDocument();
    expect(screen.getByText('Se revisó que el código se pueda crear y ejecutar')).toBeInTheDocument();
  });

  it('si esta PC no tiene el validador, lo dice sin afectar las buenas prácticas', async () => {
    const usuario = userEvent.setup();
    render(panel({ validacion: { disponible: false, motivo: 'No se encontró ScriptDom en esta PC.' } }));
    const pestana = screen.getByRole('tab', { name: /Validador SQL Server/ });
    expect(pestana).toHaveTextContent('—');
    expect(titulosFichas()).toEqual(['Transacción sin COMMIT']);
    await usuario.click(pestana);
    expect(screen.getByText('El Validador SQL Server no está disponible en esta PC')).toBeInTheDocument();
    expect(screen.getByText(/No se encontró ScriptDom en esta PC\. Las buenas prácticas se revisaron igual\./)).toBeInTheDocument();
  });

  it('sin buenas prácticas pero con validador, cada pestaña muestra lo suyo', async () => {
    const usuario = userEvent.setup();
    render(panel({ hallazgos: [], validacion: { disponible: true, alcance: 'completo', hallazgos: [SUGERENCIA] } }));
    expect(screen.getByText('Todo en orden')).toBeInTheDocument();
    await usuario.click(screen.getByRole('tab', { name: /Validador SQL Server/ }));
    expect(titulosFichas()).toEqual(['TOP sin ORDER BY']);
  });

  it('una revisión nueva vuelve a «Buenas prácticas»', async () => {
    const usuario = userEvent.setup();
    const validacion = { disponible: true, alcance: 'completo', hallazgos: [SUGERENCIA] };
    const { rerender } = render(panel({ validacion }));
    await usuario.click(screen.getByRole('tab', { name: /Validador SQL Server/ }));
    expect(titulosFichas()).toEqual(['TOP sin ORDER BY']);
    rerender(panel({ hallazgos: [{ ...PRACTICA }], validacion: { ...validacion } }));
    expect(screen.getByRole('tab', { name: /Buenas prácticas/ })).toHaveAttribute('aria-selected', 'true');
    expect(titulosFichas()).toEqual(['Transacción sin COMMIT']);
  });

  it('mientras revisa no muestra pestañas', () => {
    render(panel({ estado: 'cargando', validacion: { disponible: true, alcance: 'completo', hallazgos: [SUGERENCIA] } }));
    expect(screen.queryByRole('tablist', { name: 'Origen de las observaciones' })).not.toBeInTheDocument();
  });
});
