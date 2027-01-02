// Las palabras del simulador, explicadas para quien empieza de cero.
import { S, numero, tasa } from './util.js';

/** clave: [nombre, explicación, cómo lo verás escrito por ahí] */
export const GLOSARIO = {
  comision: ['Comisión', () => `Lo que cobra la plataforma cada vez que compras y cada vez que vendes. Aquí, ${tasa(S.estado.comisiones.mercado)} si la orden se hace al momento y ${tasa(S.estado.comisiones.limitada)} si esperas a tu precio. Comprar 100 € y venderlos al mismo precio te deja con unos ${numero(Number(S.estado.comisiones.mercado) * 200, 2)} € menos.`, 'fee'],
  neto: ['Resultado neto', 'Lo que ganas o pierdes con todo descontado, también la comisión que pagarías al vender lo que aún tienes. Es el único resultado que verás aquí.', 'beneficio neto, P&L'],
  peorcaida: ['Peor caída', 'Lo máximo que ha bajado una cartera desde su mejor momento. Si llegó a 320 € y después tocó 288 €, su peor caída es del 10 %. Te dice cuánto habrías tenido que aguantar sin vender.', 'drawdown'],
  cartera: ['Cartera', 'Todo lo que tienes, euros y criptos juntos.', 'portfolio, wallet'],
  cripto: ['Criptomoneda', 'Dinero digital que no emite ningún banco. Su precio depende solo de cuánta gente quiere comprarla o venderla en cada momento, y puede cambiar mucho en un día.', 'cripto, coin, token'],
  bitcoin: ['Bitcoin', 'La primera criptomoneda y la más grande. No hace falta comprar una entera: con 10 € compras una parte pequeña.', 'BTC'],
  ethereum: ['Ethereum', 'La segunda más grande. La moneda se llama en realidad ether, pero casi todo el mundo dice Ethereum.', 'ETH'],
  trading: ['Trading', 'Comprar y vender a menudo para intentar ganar con los cambios de precio. Es distinto de invertir, que es comprar y esperar mucho tiempo.', ''],
  almomento: ['Comprar al momento', () => `Compras o vendes ya, al mejor precio que haya en ese instante. Es rápido, pero no eliges el precio exacto y la comisión es la más alta (${tasa(S.estado.comisiones.mercado)}).`, 'orden de mercado, market'],
  amiprecio: ['Comprar a tu precio', () => `Dices el precio máximo al que compras (o el mínimo al que vendes) y esperas. La comisión es más baja (${tasa(S.estado.comisiones.limitada)}), pero quizá el precio no llegue nunca y la orden no se haga. Si a ese precio se puede hacer ya, cuenta como orden al momento.`, 'orden limitada, limit'],
  libro: ['Libro de órdenes', 'La lista de gente que quiere comprar o vender ahora mismo, con su precio y su cantidad. El simulador lee la lista real de Bitvavo. Si lo más barato no alcanza para tu compra, el resto lo compras un poco más caro.', 'order book'],
  diferencia: ['Diferencia entre comprar y vender', 'En cada instante se compra un poco más caro de lo que se vende. En Bitcoin suele ser muy poco. En monedas pequeñas puede ser bastante y es un coste más.', 'spread'],
  salidamal: ['Salida si va mal', 'El precio al que decides, antes de comprar, que venderás para no perder más. Aquí el simulador te avisa cuando se alcanza, pero vendes tú.', 'stop-loss, stop'],
  salidabien: ['Salida si va bien', 'El precio al que decides, antes de comprar, que venderás para quedarte la ganancia.', 'take-profit, objetivo'],
  riesgo: ['Riesgo', 'Lo que perderías si sale mal, que no es lo mismo que lo que gastas. Si compras 100 € y te vas cuando baja un 5 %, arriesgas unos 5 € más las comisiones.', 'risk'],
  dosporciento: ['La regla del 2 %', 'Una costumbre prudente: que ninguna compra pueda hacerte perder más del 2 % de tu cartera. Con 300 € son 6 €. Así hacen falta muchos errores seguidos para quedarte sin nada.', 'position sizing'],
  empate: ['Precio para no perder', 'Lo que tiene que subir el precio para que, al vender, recuperes lo que pagaste contando las dos comisiones.', 'break-even'],
  subibaja: ['Volatilidad', 'Cuánto sube y baja un precio en poco tiempo. En criptos, un movimiento del 5 % en un día no sorprende a nadie.', 'volatility'],
  vela: ['Vela', 'El resumen de un trozo de tiempo, aquí 4 horas: a qué precio empezó, el más alto, el más bajo y en cuál terminó.', 'candle, candlestick'],
  media: ['Media', 'El precio medio de las últimas velas. Quita los saltos y deja ver la dirección. La de 20 velas reacciona deprisa; la de 50 va más despacio.', 'media móvil, SMA'],
  cruce: ['Cruce de medias', 'Cuando la media rápida pasa por encima de la lenta, se lee como que el precio coge fuerza hacia arriba; si pasa por debajo, al revés. Es una señal muy conocida y también se equivoca a menudo.', 'crossover, golden cross'],
  tendencia: ['Tendencia', 'La dirección del precio durante un tiempo: hacia arriba, hacia abajo o de lado. Se ve muy clara cuando ya ha pasado. Mientras ocurre, no.', 'trend'],
  notocar: ['Comprar y no tocar', 'Comprar una vez y no hacer nada más. No exige acertar el momento, y por eso es la rival a la que conviene ganar antes de dedicar horas al trading.', 'hold, HODL, buy and hold'],
  periodica: ['Compra periódica', 'Comprar la misma cantidad cada semana, esté el precio como esté. Reparte la mala suerte de comprar todo en un día caro.', 'DCA'],
  bot: ['Bot', 'Un programa que compra y vende solo siguiendo una regla. No adivina nada: si la regla es mala, pierde sin cansarse.', ''],
  freno: ['Freno', 'Un tope para las malas rachas: si la cartera del bot cae demasiado desde su mejor momento, vende todo y espera la siguiente señal. No evita perder, pero corta la caída.', 'max drawdown, circuit breaker'],
  pasado: ['Prueba con datos pasados', 'Aplicar una regla a precios antiguos para ver qué habría hecho. Sirve para descartar reglas malas. No demuestra que una regla vaya a funcionar mañana.', 'backtest'],
  prisa: ['Miedo a quedarse fuera', 'Comprar con prisa porque algo sube y todo el mundo habla de ello. Suele llevar a comprar cuando ya está caro.', 'FOMO'],
  minimo: ['Mínimo por orden', 'Bitvavo no admite órdenes demasiado pequeñas: hacen falta al menos 5 € y una cantidad mínima de cada moneda.', 'minimum order'],
  prestado: ['Apalancamiento', 'Operar con dinero prestado. Multiplica lo que ganas y lo que pierdes, y puedes perderlo todo en minutos. Aquí no existe a propósito.', 'leverage, margin, x10'],
  corto: ['Venta en corto', 'Vender algo que no tienes para ganar si baja. Es más arriesgado que comprar y aquí no existe a propósito.', 'short'],
  estafa: ['Estafa', 'Si alguien te promete ganancias seguras, te mete prisa, te pide que le envíes criptos o quiere tus claves, es una estafa. Nadie serio hace ninguna de esas cosas.', 'scam'],
  impuestos: ['Impuestos', 'En España, lo que ganas o pierdes al vender criptos se declara en la renta. El simulador no lo descuenta, así que con dinero real te quedaría algo menos.', ''],
};

export const explicacion = clave => {
  const e = GLOSARIO[clave]?.[1];
  return typeof e === 'function' ? e() : e;
};

/** Los ocho pasos, en orden. El simulador comprueba solo si están hechos. */
export const PASOS = [
  { id: 'comprar', titulo: 'Haz tu primera compra', texto: 'Compra 25 € de Bitcoin al momento. Fíjate en la [[comision|comisión]]: es lo primero que pierdes, antes de que el precio se mueva.',
    boton: 'Preparar la compra', preparar: { mercado: 'BTC-EUR', lado: 'compra', tipo: 'mercado', importe: '25' } },
  { id: 'vender', titulo: 'Véndelo y mira qué ha costado', texto: 'Vende todo lo que has comprado. Aunque el precio no se haya movido, te faltarán unos céntimos: son las dos comisiones.',
    boton: 'Preparar la venta', preparar: { mercado: 'BTC-EUR', lado: 'venta', tipo: 'mercado', todo: true } },
  { id: 'esperar', titulo: 'Pon una orden a tu precio', texto: 'Elige un precio un poco más bajo que el de ahora y espera. Pagas menos comisión, pero quizá no se haga nunca. Así ves la diferencia entre comprar ya y esperar.',
    boton: 'Preparar la orden', preparar: { mercado: 'BTC-EUR', lado: 'compra', tipo: 'limitada', importe: '25' } },
  { id: 'riesgo', titulo: 'Compra arriesgando poco', texto: 'Compra 50 € o más, pero de forma que si sale mal pierdas como mucho el 2 % de tu cartera. El ticket te dice cuánto [[riesgo|arriesgas]].',
    boton: 'Preparar la compra', preparar: { mercado: 'BTC-EUR', lado: 'compra', tipo: 'mercado', importe: '100' } },
  { id: 'plan', titulo: 'Cierra una compra siguiendo tu plan', texto: 'Vende cuando el precio llegue a la salida que escribiste. Ni antes por miedo ni después por esperanza. Puede tardar días, y está bien.',
    boton: 'Ver mis planes', ir: 'cartera' },
  { id: 'diario', titulo: 'Escribe qué has aprendido', texto: 'Añade una nota a tres de tus operaciones en el Diario. Un error que has escrito se repite menos.', boton: 'Abrir el Diario', ir: 'diario' },
  { id: 'semana', titulo: 'Repasa tu primera semana', texto: 'Cuando hayan pasado siete días, copia el resumen semanal desde la Comparativa y léelo con calma.', boton: 'Ir a la Comparativa', ir: 'comparativa' },
  { id: 'doce', titulo: 'Completa doce semanas', texto: 'Con veinte operaciones o más. Antes de eso, ganar o perder es sobre todo suerte.', boton: 'Ver cómo voy', ir: 'aprender' },
];

export const MOTIVOS = {
  compra: [
    ['Estoy probando cómo funciona', 'Vale para las primeras veces. Después, busca un motivo mejor.'],
    ['Lleva días subiendo', 'Que haya subido no significa que vaya a seguir. ¿A qué precio reconocerías que te has equivocado?'],
    ['He leído una noticia', 'Cuando una noticia te llega, mucha gente ya ha comprado o vendido con ella.'],
    ['Ha bajado y creo que subirá', 'Puede seguir bajando. Por eso conviene decidir la salida ahora.'],
    ['No quiero quedarme fuera', 'Eso es prisa, no un motivo. Puedes comprar igual, y te servirá mucho al repasarlo.'],
  ],
  venta: [
    ['Ha llegado a mi salida', 'Cumplir la salida cuando duele es lo más difícil de todo esto.'],
    ['Ha llegado a mi objetivo', 'Vender cuando lo habías decidido también es seguir el plan.'],
    ['He cambiado de idea', '¿Qué sabes ahora que no sabías al comprar?'],
    ['Me da miedo que baje más', 'Compruébalo dentro de una semana: ¿tenías razón?'],
    ['Estoy probando cómo funciona', 'Vale para las primeras veces. Después, busca un motivo mejor.'],
  ],
};

export const CARTERAS = {
  manual: ['Tu cartera', 'Opcional. Si algún día quieres practicar, aquí compras y vendes tú.'],
  mantener: ['Comprar y no tocar', 'Compra 300 € de Bitcoin el primer día y no hace nada más. Es la rival a la que tiene que ganar.'],
  periodica: ['Compra periódica', 'Compra 25 € de Bitcoin cada semana durante doce semanas.'],
  bot: ['Bot de tendencia', 'Compra y vende él solo, con una regla sencilla. Es un ejemplo sin demostrar.'],
  rapido: ['Bot rápido', 'La misma regla, pero decide cada hora. Sirve para ver cuánto se va en comisiones al operar más.'],
};

export const COLOR = Object.fromEntries(['manual', 'mantener', 'periodica', 'bot', 'rapido', 'precio', 'rapida', 'lenta'].map(k => [k, `var(--s-${k})`]));
export const MONEDAS = { 'BTC-EUR': ['BTC', 'Bitcoin', 'bitcoin'], 'ETH-EUR': ['ETH', 'Ethereum', 'ethereum'] };

/** La guía de uso. Lo que depende de dónde funciona el simulador está en conexion.js. */
export const GUIA = [
  ['Qué es esto', [
    'Un bot que compra y vende Bitcoin él solo, y otras carteras para saber si lo hace bien. Los precios son los reales de Bitvavo; el dinero es ficticio.',
    'No pide tus claves de Bitvavo, no entra en tu cuenta y no sabe enviar órdenes de verdad. Solo lee precios públicos. Tampoco tiene relación con Bitvavo.']],
  ['Qué tienes que hacer', [
    'Nada. El bot decide cada cuatro horas si compra, vende o espera, y el bot rápido, cada hora. En «Mi cartera» ves cómo va y qué está haciendo.',
    'Si algún día quieres practicar tú, pulsa «A mano»: es otra cartera, con sus propios 300 €, y te va diciendo el siguiente paso.',
    'Las palabras con una línea de puntos debajo se explican al pulsarlas.']],
  ['Qué hay en cada sección', [
    '**Mi cartera**: cuánto vale la del bot, qué está haciendo y qué ha hecho. En «A mano», la que llevas tú.',
    '**Operar**: comprar y vender tú. Es opcional.',
    '**Comparativa**: todas las carteras frente a frente, y la regla del bot probada con precios antiguos.',
    '**Diario**: cada compra y cada venta, por qué se hizo y cómo acabó.',
    '**Aprender**: el glosario, ocho pasos para practicar y la lista para decidir si algún día pasas a dinero real.']],
  ['Cómo se hacen las cuentas', [
    'La cantidad que escribes al comprar es lo que pagas en total, con la comisión dentro. Los redondeos van siempre en tu contra, para no pintarte un resultado mejor del que tendrías.',
    'Las compras al momento se hacen contra el libro de órdenes real, precio a precio. Las órdenes a tu precio se hacen solo si el precio real llega.',
    'El valor de cada cartera es lo que te quedaría si lo vendieras todo ahora. Por eso, nada más comprar, sale un poco en negativo.',
    'Las comisiones se cambian en el archivo «configuracion.txt». Compruébalas de vez en cuando en la web de Bitvavo.']],
  ['Lo que no hace', [
    'No descuenta impuestos, no presta dinero y no deja apostar a que algo baje. En tu cartera a mano no vende por ti cuando el precio llega a tu salida: te avisa y decides tú.',
    'Tampoco puede imitar los nervios de jugarte tu dinero. Cuando es real, cuesta mucho más cumplir el plan.']],
];
