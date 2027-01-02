# Simulador de criptos

Un bot que compra y vende Bitcoin **él solo**, con 300 € **ficticios** y los precios reales de Bitvavo. Funciona en GitHub día y noche, sin ningún aparato encendido.

**[Abrir el panel](https://rochseaside-tech.github.io/simulador-trading-criptos-bitvavo/)**

No hay que hacer nada. El bot decide cada cuatro horas si compra, vende o espera. Cuando hace algo, GitHub avisa por correo.

## Las carteras

1. **Bot de tendencia**: compra y vende solo. Si su cartera cae un 15 % desde su máximo, vende todo y espera la siguiente señal. Su regla es un ejemplo sin demostrar.
2. **Bot rápido**: la misma regla, pero decide cada hora. Sirve para ver cuánto se va en comisiones al operar más a menudo.
3. **Comprar y no tocar**: todo en Bitcoin el primer día. Es la rival a la que el bot tiene que ganar.
4. **Compra periódica**: 25 € de Bitcoin por semana, durante doce semanas.
5. **Tu cartera**: opcional, para practicar a mano con Bitcoin y Ethereum.

## Lo que lo mantiene en marcha

Un temporizador que se pone una sola vez: en [Settings, Environments](../../settings/environments), dentro de «reloj», «Wait timer» con 10 minutos. Al acabar cada revisión, espera ese tiempo y pide la siguiente.

- **Para pararlo:** en la pestaña [Actions](../../actions/workflows/simulador.yml), los tres puntos y «Disable workflow». No se pierde nada.
- **Para que vuelva**, o si ves que lleva horas parado: «Enable workflow» si aparece, después «Run workflow» y el botón verde.

## Comprar y vender a mano

Es opcional y se hace desde el panel, en «Operar». Al enviar una orden se abre GitHub con todo escrito: pulsa el botón verde «Create» y, en uno o dos minutos, el panel te enseña cómo ha quedado. Solo se atiende a quien creó este repositorio.

## Lo que conviene saber

- Este repositorio es público: cualquiera puede ver las carteras ficticias y lo que escribas en ellas. No pongas nada personal.
- El bot revisa los precios cada diez minutos, más o menos. Si pasan más de 45 minutos sin revisar, queda anotado y no se inventan operaciones.
- No hay claves, no se entra en ninguna cuenta de Bitvavo y no existe código capaz de enviar órdenes. A Bitvavo solo se le hacen consultas públicas de precios.
- No tiene relación con Bitvavo y no promete ganancias.

## Qué hay aquí

- [`configuracion.txt`](configuracion.txt): las comisiones, por si cambian.
- [`programa/`](programa): el simulador, sus pantallas y sus pruebas automáticas.
- La rama [`carteras`](../../tree/carteras): las carteras, con una copia de cada uno de los últimos catorce días.
- `resumenes/`: el resumen de cada semana, que se guarda los lunes.

También funciona en un ordenador, con carteras aparte y sin conexión con estas. Está explicado en [`LEEME.txt`](LEEME.txt); si lo descargas de aquí, necesita tener instalado Python 3.9 o posterior.
