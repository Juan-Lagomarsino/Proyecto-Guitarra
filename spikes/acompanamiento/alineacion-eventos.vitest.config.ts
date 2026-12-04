// Config de vitest para alineacion-eventos.vitest.ts (se corre con --root ui; ver la cabecera del test).
export default {
  test: {
    globals: true,
    environment: 'node',
    include: ['../spikes/acompanamiento/*.vitest.ts'],
    testTimeout: 60000,
  },
}
