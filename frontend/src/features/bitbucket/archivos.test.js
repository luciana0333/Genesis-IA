import { armarRevision, conDiccionarioFaltante, ID_DICCIONARIO_FALTANTE, moduloDe, pesoGravedad, situacion } from './archivos';

const tabla = { id: 't', ruta: 'Tablas/OCR.Documento.sql', estado: 'agregado', tipo: 'tabla', objeto: 'OCR.Documento', contenido: 'CREATE TABLE OCR.Documento (nDocumentoId INT)', pareja: null, dudoso: false };
const indices = { id: 'i', ruta: 'Indices/OCR.Documento_IX.sql', estado: 'agregado', tipo: 'indices', objeto: 'OCR.Documento', contenido: 'CREATE INDEX IXN_Documento ON OCR.Documento (nDocumentoId)', pareja: 't', dudoso: false };
const diccionario = { id: 'd', ruta: 'Diccionarios/OCR.Documento_DD.sql', estado: 'agregado', tipo: 'diccionario_tabla', objeto: 'OCR.Documento', contenido: "EXEC sys.sp_addextendedproperty 'MS_Description'", pareja: 't', dudoso: false };
const dudoso = { id: 'p', ruta: 'Procedimientos/OCR.PA_Documento_Sel_Resumen.sql', estado: 'agregado', tipo: 'procedimiento', objeto: 'OCR.PA_Documento_Sel_Resumen', contenido: 'CREATE PROCEDURE OCR.PA_Documento_Sel_Resumen AS SELECT 1', pareja: null, dudoso: true };

describe('situacion y módulo de cada archivo', () => {
  it('un archivo dudoso no se revisa hasta que la usuaria elige (Genesis no adivina)', () => {
    expect(situacion(dudoso, undefined)).toBe('confirmar');
    expect(moduloDe(dudoso, undefined)).toBeNull();
    expect(situacion(dudoso, 'reporte')).toBe('revisar');
    expect(moduloDe(dudoso, 'reporte')).toBe('reporte');
  });

  it('sin duda se usa el módulo sugerido, y se puede cambiar o no revisar', () => {
    expect(moduloDe(tabla, undefined)).toBe('tabla');
    expect(moduloDe({ ...dudoso, dudoso: false }, 'reporte')).toBe('reporte');
    expect(situacion(tabla, 'ninguno')).toBe('omitido');
    expect(moduloDe(tabla, 'ninguno')).toBeNull();
  });

  it('eliminados e índices con su tabla no tienen tarjeta propia; el esquema va a Tablas y el script a Procedimientos', () => {
    expect(situacion({ ...tabla, tipo: 'esquema' })).toBe('revisar');
    expect(situacion({ ...tabla, tipo: 'datos' })).toBe('revisar');
    expect(situacion({ ...tabla, tipo: 'desconocido' })).toBe('sinReglas');
    expect(situacion({ ...tabla, estado: 'eliminado' })).toBe('eliminado');
    expect(situacion(indices)).toBe('adjunto');
  });
});

describe('armarRevision: lo mismo que si se pegara en el módulo', () => {
  it('la tabla lleva sus índices en la cajita de índices', () => {
    const revision = armarRevision(tabla, 'tabla', [tabla, indices]);
    expect(revision.tipoRevision).toBe('tabla_estructura');
    expect(revision.campos.sqlObject).toBe(tabla.contenido);
    expect(revision.campos.indicesScript).toBe(indices.contenido);
    expect(revision.campos.objetoNombre).toBe('OCR.Documento');
  });

  it('el diccionario se revisa con el objeto que documenta', () => {
    const revision = armarRevision(diccionario, 'diccionario_tabla', [tabla, diccionario]);
    expect(revision).toMatchObject({ tipoRevision: 'tabla', campos: { sqlObject: tabla.contenido, dictScript: diccionario.contenido } });
  });

  it('si el cambio no trae objetos para el diccionario, lo dice en vez de revisar a medias', () => {
    expect(armarRevision(diccionario, 'diccionario_tabla', [diccionario]).error).toMatch(/no trae tablas/);
    expect(armarRevision(diccionario, 'diccionario_tabla', [{ ...tabla, estado: 'eliminado' }, diccionario]).error).toMatch(/no trae tablas/);
  });

  it('procedimientos y reportes van con su código', () => {
    expect(armarRevision(dudoso, 'procedimiento', [dudoso])).toMatchObject({ tipoRevision: 'procedimiento_normal', campos: { sqlObject: dudoso.contenido } });
    expect(armarRevision(dudoso, 'reporte', [dudoso]).tipoRevision).toBe('reporte');
  });
});

// Usuaria, 9 dic.: el PR es un solo conjunto de cambios; su DD_PA se revisa contra todos los procedimientos juntos,
// solo con su firma (nombre y parámetros, hasta antes del AS), como ella los pega en Diccionarios.
const pa = (id, nombre, extra = {}) => ({
  id, ruta: `Procedimientos/${nombre}.sql`, estado: 'agregado', tipo: 'procedimiento', objeto: nombre, dudoso: false, pareja: null,
  contenido: `/* encabezado */
CREATE PROCEDURE ${nombre} (@a INT)
AS
SELECT 1`, firma: `CREATE PROCEDURE ${nombre} (@a INT)`, ...extra,
});
const ddPa = { id: 'dd', ruta: 'Diccionarios/207PSN2026_DD_PA.sql', estado: 'agregado', tipo: 'diccionario_procedimiento', objeto: 'dbo.PA_A', contenido: "EXEC sys.sp_addextendedproperty N'MS_Description', N'Procedimiento A.'", pareja: 'a', dudoso: false };

describe('diccionario de un PR: todos los objetos del cambio juntos', () => {
  it('el DD_PA va con la firma de todos los procedimientos y reportes, no solo el primero', () => {
    const archivos = [pa('a', 'dbo.PA_A'), pa('b', 'dbo.PA_B'), pa('r', 'dbo.PA_GDD_C', { tipo: 'reporte' }), ddPa, tabla];
    const revision = armarRevision(ddPa, 'diccionario_procedimiento', archivos);
    expect(revision.tipoRevision).toBe('procedimiento');
    expect(revision.campos.sqlObject)
      .toBe('CREATE PROCEDURE dbo.PA_A (@a INT)\n\nCREATE PROCEDURE dbo.PA_B (@a INT)\n\nCREATE PROCEDURE dbo.PA_GDD_C (@a INT)');
    expect(revision.campos.sqlObject).not.toMatch(/encabezado|SELECT 1|CREATE TABLE/);
    expect(revision.campos.dictScript).toBe(ddPa.contenido);
    expect(revision.campos.objetoNombre).toBe('3 procedimientos del cambio');
    expect(revision.detalle).toBe('con 3 procedimientos');
  });

  it('incluye los procedimientos aunque se marquen «No revisar» o sean dudosos, y deja fuera los eliminados', () => {
    const archivos = [pa('a', 'dbo.PA_A', { dudoso: true }), pa('b', 'dbo.PA_B', { estado: 'eliminado' }), ddPa];
    const revision = armarRevision(ddPa, 'diccionario_procedimiento', archivos);
    expect(revision.campos.sqlObject).toBe('CREATE PROCEDURE dbo.PA_A (@a INT)');
    expect(revision.campos.objetoNombre).toBe('dbo.PA_A');
    expect(revision.detalle).toBe('con 1 procedimiento');
  });

  it('sin firma (archivo antiguo) va el código completo', () => {
    const sinFirma = pa('a', 'dbo.PA_A', { firma: undefined });
    expect(armarRevision(ddPa, 'diccionario_procedimiento', [sinFirma, ddPa]).campos.sqlObject).toBe(sinFirma.contenido);
  });

  it('el DD_TB va con el código completo de todas las tablas', () => {
    const otra = { ...tabla, id: 't2', objeto: 'OCR.Lote', contenido: 'CREATE TABLE OCR.Lote (nLoteId INT)' };
    const revision = armarRevision(diccionario, 'diccionario_tabla', [tabla, otra, diccionario, pa('a', 'dbo.PA_A')]);
    expect(revision.campos.sqlObject).toBe(`${tabla.contenido}

${otra.contenido}`);
    expect(revision.detalle).toBe('con 2 tablas');
  });

  it('dos diccionarios del mismo tipo se revisan juntos en uno (el segundo va adjunto)', () => {
    const otroDd = { ...ddPa, id: 'dd2', ruta: 'Diccionarios/207PSN2026_DD_PA_02.sql', contenido: "EXEC sys.sp_addextendedproperty N'MS_Description', N'Procedimiento B.'" };
    const archivos = [pa('a', 'dbo.PA_A'), pa('b', 'dbo.PA_B'), ddPa, otroDd, diccionario, tabla];
    expect(situacion(ddPa, undefined, archivos)).toBe('revisar');
    expect(situacion(otroDd, undefined, archivos)).toBe('adjunto');
    expect(moduloDe(otroDd, undefined, archivos)).toBeNull();
    expect(situacion(diccionario, undefined, archivos)).toBe('revisar'); // el de tablas es otro tipo
    expect(armarRevision(ddPa, 'diccionario_procedimiento', archivos).campos.dictScript).toBe(`${ddPa.contenido}

${otroDd.contenido}`);
  });
});

// Usuaria, 9 dic.: PR sin diccionario de procedimientos. Si son ALTER (como el Anexo) no se observa nada; si hay un
// CREATE nuevo (por las fechas de su encabezado), se revisa su diccionario «que no viene en el cambio».
describe('PR sin diccionario de procedimientos', () => {
  const nuevo = pa('n', 'dbo.PA_N', { creaNuevo: true });
  const alter = pa('a', 'dbo.PA_A', { creaNuevo: false, firma: 'ALTER PROCEDURE dbo.PA_A (@a INT)' });
  const antiguo = pa('v', 'dbo.PA_V', { creaNuevo: false });

  it('solo ALTER o CREATE que ya existían: no se agrega nada', () => {
    expect(conDiccionarioFaltante([alter, antiguo, tabla])).toEqual([alter, antiguo, tabla]);
    expect(conDiccionarioFaltante([])).toEqual([]);
  });

  it('con un CREATE nuevo se agrega la revisión, solo con los nuevos', () => {
    const archivos = conDiccionarioFaltante([alter, nuevo, antiguo]);
    const faltante = archivos.find((archivo) => archivo.id === ID_DICCIONARIO_FALTANTE);
    expect(faltante).toMatchObject({ estado: 'faltante', tipo: 'diccionario_procedimiento', contenido: '' });
    expect(situacion(faltante, undefined, archivos)).toBe('revisar');
    const revision = armarRevision(faltante, moduloDe(faltante, undefined, archivos), archivos);
    expect(revision.campos).toMatchObject({ sqlObject: 'CREATE PROCEDURE dbo.PA_N (@a INT)', dictScript: '', objetoNombre: 'dbo.PA_N' });
    expect(revision.detalle).toBe('con 1 procedimiento');
  });

  it('si el PR trae su DD_PA no se agrega nada (se revisa con ese, con todos los procedimientos)', () => {
    const archivos = conDiccionarioFaltante([alter, nuevo, ddPa]);
    expect(archivos.some((archivo) => archivo.id === ID_DICCIONARIO_FALTANTE)).toBe(false);
    expect(armarRevision(ddPa, 'diccionario_procedimiento', archivos).campos.sqlObject).toContain('ALTER PROCEDURE dbo.PA_A');
  });

  it('un DD_PA eliminado no cuenta como diccionario', () => {
    const archivos = conDiccionarioFaltante([nuevo, { ...ddPa, estado: 'eliminado' }]);
    expect(archivos.some((archivo) => archivo.id === ID_DICCIONARIO_FALTANTE)).toBe(true);
  });
});

describe('pesoGravedad', () => {
  it('una crítica pesa más que muchas altas, y así hacia abajo', () => {
    const una = { critico: 1, alto: 0, medio: 0, bajo: 0 };
    const muchas = { critico: 0, alto: 50, medio: 99, bajo: 99 };
    expect(pesoGravedad(una)).toBeGreaterThan(pesoGravedad(muchas));
    expect(pesoGravedad(undefined)).toBe(0);
  });
});
