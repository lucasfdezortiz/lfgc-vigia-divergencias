"""Avisos de las dos estrategias diarias de OPERATIVA §34 (decisión de Lucas, 2026-12-08), dentro del vigía de la nube.

1. NOCTURNA · ORO: de lunes a jueves, compra a las 16:00 de Nueva York (22:00 en España) y venta a la apertura de las
   09:30 del día siguiente (15:30 en España). Stop = 2 × |apertura 09:30 − cierre 16:00| medio de las 20 noches previas.
2. RSI2 · US100 (Connors): con QQQ por encima de su SMA 200 y RSI(2) < 10, compra al cierre (15:50-16:00 NY); stop de
   2,5 ATR(14); venta al cierre del día en que QQQ cierra por encima de su SMA 5. La señal se calcula con QQQ (como el
   backtest) y los niveles se trasladan al US100 de MT5 (Dukascopy).
Solo llegan a Telegram la compra (🆕) y el cierre (🔚); los stops se archivan. Riesgo: VIGIA_NOCHE_RIESGO y
VIGIA_RSI2_RIESGO (0,5 % del capital de la FTMO)."""
import json, math, os, urllib.request
import numpy as np, pandas as pd

NY, MADRID = 'America/New_York', 'Europe/Madrid'
SEP = '━━━━━━━━━━━━━━━━━━'
UA = {'User-Agent': 'Mozilla/5.0'}
CAP = float(os.environ.get('XAU_FONDEO_CAPITAL', 10000))
R_NOCHE = float(os.environ.get('VIGIA_NOCHE_RIESGO', 0.005))
R_RSI2 = float(os.environ.get('VIGIA_RSI2_RIESGO', 0.005))
ORO, NDX = 'XAU%2FUSD', 'USATECH.IDX%2FUSD'
# NYSE: festivos (sin sesión) y medias sesiones (cierre a las 13:00): 2026-2027
FESTIVOS = {'2026-01-01', '2026-01-19', '2026-02-16', '2026-04-03', '2026-05-25', '2026-06-19', '2026-07-03',
            '2026-09-07', '2026-11-26', '2026-12-25', '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26',
            '2027-05-31', '2027-06-18', '2027-07-05', '2027-09-06', '2027-11-25', '2027-12-24'}
MEDIAS = {'2026-11-27', '2026-12-24', '2027-11-26'}
NOTA_NOCHE = ('🧭 Backtest oro 2023-26: 670 noches, acierto 57 %, E +0,078R antes de swap, PF 1,37 / 1,32; con GLD '
              '2005-26, la subida del oro se concentra de noche (+4,1 pb por noche, t = 3,6). Pierde en fases bajistas del '
              'oro (2011-15, 2021-22). OPERATIVA §34.')
NOTA_RSI2 = ('🧭 Backtest QQQ 2000-26: 221 ops, acierto 69 %, E +0,125R, PF 1,79 / 1,66 (2000-14 / 2015-26), t = 3,3. '
             'OPERATIVA §34.')


def sesion(d):
    """¿Hay sesión de Nueva York ese día (fecha)?"""
    return d.weekday() < 5 and str(d) not in FESTIVOS


def siguiente_sesion(d):
    d = d + pd.Timedelta(days=1)
    while not sesion(d):
        d += pd.Timedelta(days=1)
    return d


def duka(ins, iv, hasta, paginas=1):
    """Velas cerradas de Dukascopy hasta `hasta` (UTC), `paginas` × 1500 hacia atrás."""
    trozos, ts = [], int(hasta.timestamp() * 1000)
    for _ in range(paginas):
        u = (f'https://freeserv.dukascopy.com/2.0/?path=chart/json3&instrument={ins}&offer_side=B&interval={iv}'
             f'&splits=true&stocks=true&limit=1500&time_direction=P&timestamp={ts}&jsonp=_cb')
        t = urllib.request.urlopen(urllib.request.Request(u, headers=dict(UA, Referer='https://freeserv.dukascopy.com/')),
                                   timeout=20).read().decode()
        a = json.loads(t[t.index('(') + 1:t.rindex(')')])
        if not a:
            break
        trozos.append(pd.DataFrame(a, columns=['t', 'Open', 'High', 'Low', 'Close', 'Vol']))
        ts = int(a[0][0]) - 1
    d = pd.concat(trozos); d.index = pd.to_datetime(d.pop('t'), unit='ms', utc=True)
    d = d.sort_index(); return d[~d.index.duplicated(keep='last')]


def precio(ins, ahora):
    d = duka(ins, '1MIN', ahora)
    if ahora - d.index[-1] > pd.Timedelta(minutes=15):
        raise ValueError(f'{ins}: sin precio reciente')
    return float(d.Close.iloc[-1])


def lotes(riesgo, dist, valor):
    """Lotes para arriesgar `riesgo` $ con un stop de `dist` y `valor` $ por punto y lote (mínimo 0,01)."""
    n = math.floor(riesgo / (dist * valor) * 100) / 100
    return max(0.01, n), max(0.01, n) * dist * valor


def linea_lotes(r, lt, perd):
    txt = f"Lotes FTMO ({r:.1%}): <b>{lt:.2f}</b> → SL <b>−{perd:.0f} $</b>"
    if perd > CAP * r * 1.15:
        txt += (f"\n⚠️ Con el lote mínimo (0,01) el riesgo es de {perd:.0f} $ ({perd / CAP:.1%}), más que el "
                f"{r:.1%}: entra solo si cabe en lo que te queda del día, o sáltate esta.")
    return txt


def hora_es(t):
    return t.tz_convert(MADRID).strftime('%H:%M')


# ---------------------------------------------------------------- 1. Nocturna del oro
def dist_noche(ahora):
    """2 × media de |apertura 09:30 − cierre 16:00| de Nueva York en las 20 noches previas (velas de 30 min; Dukascopy da
    1.000 por consulta, ≈ 17-20 noches)."""
    d = duka(ORO, '30MIN', ahora)
    ny = d.index.tz_convert(NY)
    cierre = d[(ny.hour == 15) & (ny.minute == 30)].Close              # vela 15:30-16:00 → cierre de las 16:00
    apert = d[(ny.hour == 9) & (ny.minute == 30)].Open                 # apertura de las 09:30
    cierre.index = cierre.index.tz_convert(NY).date; apert.index = apert.index.tz_convert(NY).date
    movs = []
    for f in cierre.index:
        f1 = siguiente_sesion(pd.Timestamp(f)).date()
        if (pd.Timestamp(f1) - pd.Timestamp(f)).days == 1 and f1 in apert.index and f1 < ahora.tz_convert(NY).date():
            movs.append(abs(apert[f1] - cierre[f]))
    if len(movs) < 10:
        raise ValueError(f'solo {len(movs)} noches para el stop')
    return 2 * float(np.mean(movs[-20:])), len(movs[-20:])


def noche(ahora, est, salida, prueba=False):
    ny = ahora.tz_convert(NY); hoy = ny.normalize().tz_localize(None); h = ny.hour + ny.minute / 60
    abierta = est.get('noche')
    # cierre: a partir de las 09:30 NY del día de salida
    if abierta and str(ny.date()) >= abierta['sale'] and h >= 9.5:
        sl, ent = abierta['sl'], abierta['ent']
        d = duka(ORO, '15MIN', ahora)
        tramo = d[d.index >= pd.Timestamp(abierta['t'])]
        if (tramo.Low <= sl).any():
            salida.append((ahora, f"⛔ <b>STOP · nocturna del oro</b>: tocado <code>{sl:.2f}</code> (−1R) durante la noche."))
        else:
            p = precio(ORO, ahora); r = (p - ent) / (ent - sl)
            salida.append((ahora, '\n'.join([
                f"🔚 🔴 <b>CIERRA LA COMPRA NOCTURNA · ORO (XAUUSD)</b> · {hora_es(ahora)}",
                f"Apertura de Nueva York: vende a mercado los {abierta['lotes']:.2f} lotes comprados ayer a "
                f"<code>{ent:.2f}</code>.",
                f"Precio ahora ≈ <code>{p:.2f}</code> → <b>{r:+.2f}R</b> ({(p - ent) * abierta['lotes'] * 100:+.0f} $ aprox., "
                "antes del swap).",
                "⚠️ Si el SL ya saltó en MT5, no hagas nada."])))
        est['noche'] = None
        return
    # entrada: de lunes a jueves con sesión hoy y mañana, de 15:50 a 16:00 NY
    clave = f'noche|{ny.date()}'
    if abierta or clave in est['enviados'] or not (15 + 50 / 60 <= h < 16 or prueba):
        return
    if not sesion(hoy) or ny.weekday() > 3:
        return
    sale = siguiente_sesion(hoy)
    if (sale - hoy).days != 1:
        return
    dist, n = dist_noche(ahora)
    ent = precio(ORO, ahora); sl = ent - dist
    lt, perd = lotes(CAP * R_NOCHE, dist, 100)
    sale_es = pd.Timestamp(f'{sale.date()} 09:30', tz=NY)
    salida.append((ahora, '\n'.join([
        f"🆕 🟢 <b>COMPRA NOCTURNA · ORO (XAUUSD)</b> · {hora_es(ahora)}",
        f"Largo de una noche: compra al cierre de Nueva York (16:00 = {hora_es(pd.Timestamp(f'{hoy.date()} 16:00', tz=NY))} "
        f"en España) y vende mañana a las {hora_es(sale_es)} (09:30 de Nueva York).",
        NOTA_NOCHE, SEP, '📋 <b>ORDEN PARA MT5</b>',
        f"Tipo: <b>buy a mercado</b> entre las {hora_es(pd.Timestamp(f'{hoy.date()} 15:55', tz=NY))} y las "
        f"{hora_es(pd.Timestamp(f'{hoy.date()} 16:00', tz=NY))}",
        f"Entrada ≈ <code>{ent:.2f}</code>",
        f"SL: <code>{sl:.2f}</code> ({dist:.2f} $, 2 × movimiento nocturno medio de {n} noches)",
        f"TP: no hay; se cierra a mano mañana a las {hora_es(sale_es)} (te aviso con 🔚)",
        linea_lotes(R_NOCHE, lt, perd), SEP,
        "⚠️ Revisa en MetriX que la pérdida del SL cabe en lo que te queda del día (−20 $ de margen). El swap de la "
        "noche corre a tu cargo."])))
    est['noche'] = dict(ent=ent, sl=sl, lotes=lt, t=str(ahora), sale=str(sale.date()))
    est['enviados'].append(clave)


# ---------------------------------------------------------------- 2. RSI(2) de Connors en el US100
def qqq(ahora):
    u = 'https://query1.finance.yahoo.com/v8/finance/chart/QQQ?interval=1d&range=2y'
    r = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20).read())['chart']['result'][0]
    q = r['indicators']['quote'][0]
    d = pd.DataFrame({k.capitalize(): q[k] for k in ('open', 'high', 'low', 'close')},
                     index=pd.to_datetime(r['timestamp'], unit='s', utc=True).tz_convert(NY).date).dropna()
    d = d[~pd.Index(d.index).duplicated(keep='last')]
    return d[[x <= ahora.tz_convert(NY).date() for x in d.index]]


def indicadores_rsi2(d):
    c = d.Close; dl = c.diff()
    up = dl.clip(lower=0).ewm(alpha=0.5, adjust=False).mean(); dn = (-dl.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    tr = pd.concat([d.High - d.Low, (d.High - c.shift()).abs(), (d.Low - c.shift()).abs()], axis=1).max(axis=1)
    return dict(c=c.iloc[-1], rsi=(100 - 100 / (1 + up / dn)).iloc[-1], s200=c.rolling(200).mean().iloc[-1],
                s5=c.rolling(5).mean().iloc[-1], atr=tr.rolling(14).mean().iloc[-1])


def rsi2(ahora, est, salida, prueba=False):
    ny = ahora.tz_convert(NY); h = ny.hour + ny.minute / 60; hoy = ny.date()
    if not (15 + 50 / 60 <= h < 16 or prueba) or not sesion(pd.Timestamp(hoy)) or str(hoy) in MEDIAS:
        return
    clave = f'rsi2|{hoy}'
    if clave in est['enviados']:
        return
    d = qqq(ahora)
    if d.index[-1] != hoy:
        raise ValueError('QQQ de Yahoo sin la vela de hoy')
    x = indicadores_rsi2(d); pos = est.get('rsi2')
    est['enviados'].append(clave)
    if pos:
        u = duka(NDX, '1HOUR', ahora); u = u[u.index >= pd.Timestamp(pos['t'])]
        if (u.Low <= pos['sl']).any():
            salida.append((ahora, f"⛔ <b>STOP · RSI2 US100</b>: tocado <code>{pos['sl']:.2f}</code> (−1R)."))
            est['rsi2'] = None
        elif x['c'] > x['s5']:
            p = precio(NDX, ahora); r = (p - pos['ent']) / (pos['ent'] - pos['sl'])
            salida.append((ahora, '\n'.join([
                f"🔚 🔴 <b>CIERRA LA COMPRA · RSI2 · US100</b> · {hora_es(ahora)}",
                f"QQQ cierra por encima de su media de 5 días ({x['c']:.2f} &gt; {x['s5']:.2f}): vende a mercado antes de "
                f"las 22:00 los {pos['lotes']:.2f} lotes comprados el {pos['dia']} a <code>{pos['ent']:.2f}</code>.",
                f"Precio ahora ≈ <code>{p:.2f}</code> → <b>{r:+.2f}R</b> ({(p - pos['ent']) * pos['lotes']:+.0f} $ aprox.).",
                "⚠️ Si el SL ya saltó en MT5, no hagas nada."])))
            est['rsi2'] = None
        return
    if not (x['c'] > x['s200'] and x['rsi'] < 10):
        return
    p = precio(NDX, ahora); dist = 2.5 * x['atr'] / x['c'] * p; sl = p - dist
    lt, perd = lotes(CAP * R_RSI2, dist, 1.0)          # US100.cash de la FTMO: 1 $ por punto y lote
    salida.append((ahora, '\n'.join([
        f"🆕 🟢 <b>COMPRA · RSI2 · US100</b> · {hora_es(ahora)}",
        f"Caída fuerte dentro de una tendencia alcista: QQQ {x['c']:.2f} por encima de su SMA 200 ({x['s200']:.2f}) y "
        f"RSI(2) = {x['rsi']:.1f} &lt; 10.",
        NOTA_RSI2, SEP, '📋 <b>ORDEN PARA MT5</b>',
        f"Tipo: <b>buy a mercado</b> antes de las {hora_es(pd.Timestamp(f'{hoy} 16:00', tz=NY))} (cierre de Nueva York)",
        f"Entrada ≈ <code>{p:.2f}</code>",
        f"SL: <code>{sl:.2f}</code> ({dist:.0f} pt, 2,5 ATR de 14 días)",
        "TP: no hay; se vende al cierre del día en que QQQ supere su media de 5 días (te aviso con 🔚; suele tardar 2-5 días)",
        linea_lotes(R_RSI2, lt, perd), SEP,
        "⚠️ Se mantiene varias noches (y el fin de semana, si toca): en la evaluación está permitido. Revisa en MetriX "
        "que el SL cabe en lo que te queda del día."])))
    est['rsi2'] = dict(ent=p, sl=sl, lotes=lt, t=str(ahora), dia=str(hoy))


def avisos(ahora, estado, salida, errores, prueba=False):
    est = estado.setdefault('diarias', {})
    est.setdefault('enviados', [])
    for nom, f in (('nocturna del oro', noche), ('RSI2 US100', rsi2)):
        try:
            f(ahora, est, salida, prueba)
        except Exception as ex:
            errores.append(f'{nom}: {ex}')
    est['enviados'] = est['enviados'][-200:]
