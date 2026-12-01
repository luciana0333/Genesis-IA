import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { FichaTableScan } from './FichaTableScan';

const tabla = (nombre, filasTabla, consulta = 1) => ({
  tabla: nombre, consulta, filasTabla, filasLeidas: filasTabla, filasDevueltas: 1,
  grande: filasTabla >= 1_000_000, nodos: [{ consulta, nodo: '1' }],
});

describe('FichaTableScan (opción H)', () => {
  it('separa las tablas grandes (optimizar) de las demás (evaluar la PK)', () => {
    const hallazgo = {
      regla: 'TABLE_SCAN_DETECTADO',
      tablas: [tabla('[dbo].[Creditos]', 12_400_000, 2), tabla('[dbo].[Clientes]', 2_800_000, 4),
        tabla('[dbo].[TipoCambio]', 3200, 1)],
    };
    render(<FichaTableScan hallazgo={hallazgo} />);
    expect(screen.getByText('Se identificaron 3 Table Scan dentro del procedimiento.')).toBeInTheDocument();

    const optimizar = screen.getByRole('region', { name: 'Optimizar la consulta' });
    expect(within(optimizar).getByText('2 tablas')).toBeInTheDocument();
    expect(within(optimizar).getByText('[dbo].[Creditos]')).toBeInTheDocument();
    expect(within(optimizar).getByText('12,400,000')).toBeInTheDocument();
    expect(within(optimizar).getByText(/^Se recomienda optimizar la consulta/)).toBeInTheDocument();
    expect(within(optimizar).queryByText('[dbo].[TipoCambio]')).not.toBeInTheDocument();

    const pk = screen.getByRole('region', { name: 'Evaluar la PK CLUSTERED' });
    expect(within(pk).getByText('1 tabla')).toBeInTheDocument();
    expect(within(pk).getByText('[dbo].[TipoCambio]')).toBeInTheDocument();
    expect(within(pk).getByText(/^Se recomienda evaluar agregar una PK CLUSTERED/)).toBeInTheDocument();
  });

  it('con solo tablas grandes no muestra el recuadro de la PK', () => {
    render(<FichaTableScan hallazgo={{ regla: 'TABLE_SCAN_DETECTADO', tablas: [tabla('[dbo].[Creditos]', 12_400_000)] }} />);
    expect(screen.getByText('Se ha identificado un Table Scan dentro del procedimiento.')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Optimizar la consulta' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Evaluar la PK CLUSTERED' })).not.toBeInTheDocument();
  });

  it('sin el plan a mano no ofrece la imagen', () => {
    render(<FichaTableScan hallazgo={{ regla: 'TABLE_SCAN_DETECTADO', tablas: [tabla('[dbo].[Creditos]', 12_400_000)] }} />);
    expect(screen.queryByRole('button', { name: /Ver imagen/ })).not.toBeInTheDocument();
  });
});
