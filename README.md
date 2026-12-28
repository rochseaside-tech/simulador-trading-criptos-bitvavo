# Simulador de criptos

Cuatro carteras de 300 € **ficticios** con los precios reales de Bitvavo, para aprender a comprar y vender sin arriesgar nada. Funciona solo en GitHub, sin ningún aparato encendido.

**[Abrir el panel](https://rochseaside-tech.github.io/simulador-trading-criptos-bitvavo/)**

## Las cuatro carteras

1. **Tu cartera**: compras y vendes tú, Bitcoin y Ethereum.
2. **Comprar y no tocar**: todo en Bitcoin el primer día. Es la rival a la que hay que ganar.
3. **Compra periódica**: 25 € de Bitcoin por semana, durante doce semanas.
4. **Bot de tendencia**: compra y vende solo. Su regla es un ejemplo sin demostrar.

## Comprar y vender

Se hace desde el panel. Al enviar una orden se abre GitHub con todo escrito: pulsa el botón verde «Create» y, en uno o dos minutos, el panel te enseña cómo ha quedado. Solo se atiende a quien creó este repositorio.

Cuando una orden se hace, el precio llega a una de tus salidas o el bot hace algo, GitHub te avisa por correo.

## Pararlo y volver a ponerlo en marcha

En la pestaña [Actions](../../actions/workflows/simulador.yml), pulsa los tres puntos y «Disable workflow». No se pierde nada.

Para que vuelva, o si ves que lleva horas parado, pulsa «Enable workflow» si aparece, después «Run workflow» y el botón verde.

Lo que lo mantiene en marcha es un temporizador que se pone una sola vez: en [Settings, Environments](../../settings/environments), dentro de «reloj», marca «Wait timer», escribe 10 y guarda.

## Lo que conviene saber

- Este repositorio es público: cualquiera puede ver las carteras ficticias y lo que escribas en ellas. No pongas nada personal.
- GitHub revisa los precios cada diez minutos, más o menos, y a veces se retrasa. Si pasan más de 45 minutos, queda anotado y no se inventan operaciones.
- No hay claves, no se entra en ninguna cuenta de Bitvavo y no existe código capaz de enviar órdenes. A Bitvavo solo se le hacen consultas públicas de precios.
- No tiene relación con Bitvavo y no promete ganancias.

## Qué hay aquí

- [`configuracion.txt`](configuracion.txt): las comisiones, por si cambian.
- [`programa/`](programa): el simulador, sus pantallas y sus pruebas automáticas.
- La rama [`carteras`](../../tree/carteras): tus carteras, con una copia de cada uno de los últimos catorce días.
- `resumenes/`: el resumen de cada semana, que se guarda los lunes.

También funciona en un ordenador, con carteras aparte y sin conexión con estas. Está explicado en [`LEEME.txt`](LEEME.txt); si lo descargas de aquí, necesita tener instalado Python 3.9 o posterior.
