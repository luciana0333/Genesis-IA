import { describe, expect, it } from 'vitest';
import { agregarIndices, avisoIndicesMovidos, separarIndices } from './separarIndices';

const SCRIPT = `BEGIN TRY
BEGIN TRANSACTION
	CREATE TABLE OCR.Documento (
		nDocumentoId INT IDENTITY(1,1) NOT NULL,
		cDocumentoId VARCHAR(50) NOT NULL,
		CONSTRAINT PK_Documento_nDocumentoId PRIMARY KEY(nDocumentoId),
		CONSTRAINT IXUN_Documento_CDocumentoId UNIQUE (cDocumentoId)
	);

	CREATE NONCLUSTERED INDEX IXN_Documento_NEstado
		ON OCR.Documento (nEstado ASC);

	-- índice con INCLUDE y sin «;»
	CREATE UNIQUE NONCLUSTERED INDEX IXUN_Documento_cDocumentoId
		ON OCR.Documento (cDocumentoId) INCLUDE (nDocumentoId)
	PRINT 'CREATE TABLES SUCCESS';
COMMIT TRANSACTION
END TRY
BEGIN CATCH
	IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION
END CATCH;`;

describe('separarIndices', () => {
  it('saca los CREATE INDEX y deja la tabla con su PK y UNIQUE', () => {
    const { tabla, indices, cantidad } = separarIndices(SCRIPT);
    expect(cantidad).toBe(2);
    expect(indices).toBe('CREATE NONCLUSTERED INDEX IXN_Documento_NEstado\n\t\tON OCR.Documento (nEstado ASC);\n\n'
      + 'CREATE UNIQUE NONCLUSTERED INDEX IXUN_Documento_cDocumentoId\n\t\tON OCR.Documento (cDocumentoId) INCLUDE (nDocumentoId)');
    expect(tabla).not.toMatch(/CREATE\s+(UNIQUE\s+)?NONCLUSTERED\s+INDEX/);
    expect(tabla).toContain('CONSTRAINT IXUN_Documento_CDocumentoId UNIQUE (cDocumentoId)');
    expect(tabla).toContain("PRINT 'CREATE TABLES SUCCESS';");
    expect(tabla).toContain('-- índice con INCLUDE y sin «;»');
    expect(tabla).not.toMatch(/\n[ \t]*\n[ \t]*\n/);
  });

  it('no mueve nada con solo la tabla, solo índices o un índice de una temporal', () => {
    expect(separarIndices('CREATE TABLE dbo.Cliente (nId INT NOT NULL);')).toBeNull();
    expect(separarIndices('CREATE INDEX IXN_Cliente_nId ON dbo.Cliente (nId);')).toBeNull();
    expect(separarIndices('CREATE TABLE #t (nId INT);\nCREATE INDEX IX_t ON #t (nId);')).toBeNull();
    expect(separarIndices('CREATE TABLE dbo.Cliente (nId INT NOT NULL);\nCREATE INDEX IX_t ON #t (nId);')).toBeNull();
    expect(separarIndices('')).toBeNull();
  });

  it('no toma un CREATE INDEX escrito en un comentario o en un texto', () => {
    const sql = "CREATE TABLE dbo.Cliente (nId INT NOT NULL);\n-- CREATE INDEX IXN_x ON dbo.Cliente (nId);\nPRINT 'CREATE INDEX listo';";
    expect(separarIndices(sql)).toBeNull();
  });

  it('agrega debajo de lo que ya había y arma el aviso', () => {
    expect(agregarIndices('CREATE INDEX A ON t (a);\n', 'CREATE INDEX B ON t (b);'))
      .toBe('CREATE INDEX A ON t (a);\n\nCREATE INDEX B ON t (b);');
    expect(agregarIndices('', 'CREATE INDEX B ON t (b);')).toBe('CREATE INDEX B ON t (b);');
    expect(avisoIndicesMovidos(1)).toBe('Se movió 1 índice a la cajita Índices.');
    expect(avisoIndicesMovidos(7)).toBe('Se movieron 7 índices a la cajita Índices.');
  });
});
