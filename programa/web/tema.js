// Modo claro u oscuro. Se aplica antes de dibujar nada, para que la página no parpadee.
(() => {
  const raiz = document.documentElement, sistema = matchMedia('(prefers-color-scheme: dark)');
  let elegido = null;
  try { elegido = localStorage.getItem('tema'); } catch { /* sin permiso para guardar, manda el sistema */ }
  const poner = () => {
    const tema = ['claro', 'oscuro'].includes(elegido) ? elegido : sistema.matches ? 'oscuro' : 'claro';
    raiz.dataset.tema = tema;
    document.querySelector('meta[name=theme-color]').content = tema === 'oscuro' ? '#0b1a1f' : '#0c2f36';      // el borde del navegador, en el móvil
  };
  sistema.addEventListener('change', poner);
  window.cambiarTema = () => {
    elegido = raiz.dataset.tema === 'oscuro' ? 'claro' : 'oscuro';
    try { localStorage.setItem('tema', elegido); } catch { /* dura hasta cerrar la pestaña */ }
    poner();
  };
  poner();
})();
