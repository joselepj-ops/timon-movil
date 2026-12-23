# -*- coding: utf-8 -*-
"""ANZUELO para TIMON MOVIL 3.4 (lo ejecuta GitHub justo despues de timon_movil.py, a las 06:00 y a las 19:30).
Misma logica que TIMON movil:
1. Datos del PC: lee anzuelo_pc.csv de Google Drive (lo deja ANZUELO 1.3 al abrirse). Si es mas nuevo que el guardado, manda.
2. Lo posterior al PC: EODHD (S&P 500 con su minimo del dia y los 12 datos del termometro). FRED: tipos a 10 anos y a 3 meses.
   Si EODHD no da el S&P 500, se usan los cierres que ya tiene TIMON movil.
3. El termometro se calcula cualquier dia en que falte la nota de la ultima semana cerrada. Solo se pide lo que falta.
4. Nunca se pasa de 20 consultas de EODHD al dia, contando las de TIMON. Si a TIMON le faltan datos, se le guardan 5.
Reglas: las de ANZUELO 1.3 (termometro, caida rapida, salida del bache; venta a las 78 semanas).
No toca ningun archivo de TIMON: solo lee precios.csv y eodhd.json. Deja el resultado en docs/datos/anzuelo.json."""
import os, re, csv, json, datetime as dt, urllib.request, time, traceback
BASE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(BASE, 'docs', 'datos')
F_ID = os.path.join(BASE, 'anzuelo_drive_id.txt')
F_PC = os.path.join(DIR, 'anzuelo_pc.csv')          # ultimo archivo del PC aceptado
F_CACHE = os.path.join(DIR, 'anzuelo_cache.json')   # lo descargado por GitHub
F_SAL = os.path.join(DIR, 'anzuelo.json')           # lo que lee la pagina
F_PRE = os.path.join(DIR, 'precios.csv')            # de TIMON movil (solo lectura)
F_EOD = os.path.join(DIR, 'eodhd.json')             # de TIMON movil (solo lectura)
CAB = {'User-Agent': 'timon-movil/3.4 (GitHub Actions)'}
CORTE, NOTA_MAX, SEM_SIN, DIAS_VENTA = 95, 4, 26, 546
FIN_ESTUDIO = '2026-12-18'
TOPE, RESERVA = 20, 5
MIN_D, MIN_S = 3000, 600              # un archivo del PC con menos dias o semanas no se acepta
UN = dt.timedelta(days=1)
# nombre -> (codigo de EODHD, usa cierre ajustado)
CODIGOS = {'GLD': ('GLD.US', 1), 'HYG': ('HYG.US', 1), 'IEF': ('IEF.US', 1), 'IYT': ('IYT.US', 1), 'SOXX': ('SOXX.US', 1), 'VEU': ('VEU.US', 1),
           'XLU': ('XLU.US', 1), 'XLY': ('XLY.US', 1), 'TIP': ('TIP.US', 1), 'COBRE': ('CPER.US', 1), 'PLATA': ('XAGUSD.FOREX', 0), 'DOLAR': ('DXY.INDX', 0)}
# orden de ANZUELO: a, b, 'b' = riesgo por debajo de la media, 's' = por encima
PARES = [('COBRE', 'GLD', 'b'), ('HYG', 'IEF', 'b'), ('IYT', 'SPY', 'b'), ('SOXX', 'SPY', 'b'), ('VEU', 'SPY', 'b'),
         ('GLD', 'PLATA', 's'), ('DOLAR', '', 's'), ('XLU', 'XLY', 's'), ('IEF', 'TIP', 's')]
INDIC = ['cobre / oro', 'HYG / IEF', 'IYT / SPY', 'SOXX / SPY', 'VEU / SPY', 'oro / plata', 'dólar', 'XLU / XLY', 'IEF / TIP', 'tipos a 10 años menos 3 meses']
NOM = {'termo': 'termómetro', 'rapida': 'caída rápida', 'salida': 'salida del bache'}

# ---------------- utilidades ----------------
def D(s): return dt.date.fromisoformat(s)
def es(d): return d.strftime('%d/%m/%Y')
def ent(x): return '{:,.0f}'.format(x).replace(',', '.')
def leer_json(fn, defecto):
    try:
        with open(fn, encoding='utf-8') as fh: return json.load(fh)
    except Exception: return defecto
def guardar(fn, texto):
    with open(fn + '.tmp', 'w', encoding='utf-8', newline='') as fh: fh.write(texto)
    os.replace(fn + '.tmp', fn)
def bajar(url, intentos=3):
    err = ''
    for k in range(intentos):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=CAB), timeout=60) as r: return r.read().decode('utf-8', 'replace')
        except Exception as e:
            err = str(e)
            if k < intentos - 1: time.sleep(5 * (k + 1))
    raise RuntimeError(err)
def ahora_utc(): return dt.datetime.now(dt.timezone.utc)
def hoy_ny():
    try:
        from zoneinfo import ZoneInfo
        return ahora_utc().astimezone(ZoneInfo('America/New_York')).date()
    except Exception: return (ahora_utc() - dt.timedelta(hours=5)).date()

# ---------------- calendario de la bolsa de EE. UU. (el mismo de ANZUELO) ----------------
def pascua(y):
    a = y % 19; b = y // 100; c = y % 100; d = b // 4; e = b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30; i = c // 4; k = c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451; q = h + l - 7 * m + 114
    return dt.date(y, q // 31, q % 31 + 1)
def lunes_n(y, m, n):
    d = dt.date(y, m, 1)
    while d.weekday() != 0: d += UN
    return d + 7 * (n - 1) * UN
def obs(d): return d - UN if d.weekday() == 5 else d + UN if d.weekday() == 6 else d
def festivos(y):
    u = dt.date(y, 5, 31)
    while u.weekday() != 0: u -= UN
    j = dt.date(y, 11, 1)
    while j.weekday() != 3: j += UN
    l = {obs(dt.date(y, 1, 1)), lunes_n(y, 1, 3), lunes_n(y, 2, 3), pascua(y) - 2 * UN, u, obs(dt.date(y, 7, 4)), lunes_n(y, 9, 1), obs(dt.date(y, 12, 25)), j + 21 * UN}
    if y >= 2022: l.add(obs(dt.date(y, 6, 19)))
    return l
def hay_bolsa(d): return d.weekday() < 5 and d not in festivos(d.year)
def sig_sesion(d):
    d += UN
    while not hay_bolsa(d): d += UN
    return d
def ant_sesion(d):
    d -= UN
    while not hay_bolsa(d): d -= UN
    return d
def vie(d): return d + (4 - d.weekday()) * UN if d.weekday() < 6 else d + 5 * UN   # domingo: semana siguiente
def ult_sesion_sem(v): return v if hay_bolsa(v) else ant_sesion(v)

# ---------------- archivo del PC ----------------
def leer_pc(t):
    l = [x.strip() for x in t.lstrip('\ufeff').splitlines() if x.strip()]
    m = re.match(r'# ANZUELO \S+ generado=(\d{4}-\d\d-\d\d \d\d:\d\d) ultimo=(\d{4}-\d\d-\d\d)$', l[0]) if l else None
    if not m: raise RuntimeError('el archivo de Drive no es de Anzuelo')
    if l[-1] != 'FIN': raise RuntimeError('archivo cortado')
    dias, sem = {}, {}
    for x in l[1:-1]:
        p = x.split(',')
        if p[0] == 'D': dias[D(p[1])] = (float(p[2]), float(p[3]))
        elif p[0] == 'S': sem[D(p[1])] = ([int(k) for k in p[2:12]], float(p[12]) if p[12] else None)
    if len(dias) < MIN_D or len(sem) < MIN_S or max(dias) != D(m.group(2)): raise RuntimeError('archivo incompleto')
    return dias, sem, m.group(2), m.group(1)

# ---------------- motor (igual que ANZUELO en el PC) ----------------
def motor(dias, notas):
    """dias: {fecha: (cierre, minimo)}; notas: {viernes: [10 valores 0/1/-1]}"""
    F = sorted(dias); C = [dias[d][0] for d in F]; L = [dias[d][1] for d in F]; n = len(F)
    ult_ses, wc, vs = {}, [], []
    for i, d in enumerate(F):
        v = vie(d)
        if not vs or vs[-1] != v: vs.append(v); wc.append(C[i])
        else: wc[-1] = C[i]
        ult_ses[v] = d
    if vie(sig_sesion(F[-1])) == vie(F[-1]): cerradas = len(vs) - 1
    else: cerradas = len(vs)
    ok = set(vs[:cerradas]); sen = []; ut = ur = None; at = ar = True; lo = 0
    for i, d in enumerate(F):
        try: ini = d.replace(year=d.year - 1)
        except ValueError: ini = d.replace(year=d.year - 1, day=28)
        while F[lo] <= ini: lo += 1
        m = max(C[lo:i + 1]); im = max(k for k in range(lo, i + 1) if C[k] == m); mp = max(C[lo:i]) if i > lo else 0
        if C[i] >= m: at = ar = True; ut = ur = None
        if at and mp > 0 and L[i] <= 0.9 * mp:
            at = False; v = vie(d)
            if not (ult_ses[v] == d and v in ok): v -= 7 * UN
            e = notas.get(v); fal = [k for k in range(10) if e[k] < 0] if e else list(range(10))
            nota = sum(x for x in e if x > 0) if e else 0
            ut = dict(dia=d, nota=nota, faltan=fal, compra=not fal and nota <= NOTA_MAX, semana=v)
            if ut['compra']: sen.append((d, 'termo'))
        if ar and C[i] <= 0.85 * m:
            ar = False; q = (d - F[im]).days; ur = dict(dia=d, dias=q, compra=q <= CORTE)
            if ur['compra']: sen.append((d, 'rapida'))
    hay = False; um = F[0]
    for i in range(52, cerradas):
        if wc[i] >= max(wc[i - 52:i + 1]):
            if hay and (vs[i] - um).days >= 7 * SEM_SIN: sen.append((ult_ses[vs[i]], 'salida'))
            um = vs[i]; hay = True
    sen.sort(key=lambda x: (x[0], x[1])); ops = []
    def real(p):
        for d in F[max(0, n - 900):] if p >= F[max(0, n - 900)] else F:
            if d >= p: return d
        return p
    for d, t in sen:
        if ops and d <= real(ops[-1]['prevista']): ops[-1]['prevista'] = d + DIAS_VENTA * UN; ops[-1]['ext'].append((d, t))
        else: ops.append(dict(senal=d, tipo=t, prevista=d + DIAS_VENTA * UN, ext=[]))
    return dict(ops=ops, ut=ut, ur=ur, max=m, dia_max=F[im], cierre=C[-1], ultimo=F[-1], um=um, max_sem=max(wc[max(0, cerradas - 52):cerradas]), ult_ses=ult_ses, cerradas=vs[:cerradas])

# ---------------- termometro calculado aqui ----------------
def termometro(series, spy, curva, semanas, ult_ses):
    """series: {nombre: {fecha: valor}}. Devuelve {viernes: [10]} con -1 donde falta."""
    W, U = {}, {}
    for k, s in list(series.items()) + [('SPY', spy)]:
        w, u = {}, {}
        for d in sorted(s):
            if d.weekday() < 5: w[vie(d)] = s[d]; u[vie(d)] = d
        W[k] = w; U[k] = max(s) if s else None; U[k + '#'] = u
    def llega(k, v): return v in U[k + '#'] and (U[k + '#'][v] >= ult_ses[v] or U[k] > v)
    out = {v: [-1] * 10 for v in semanas}
    for q, (a, b, sent) in enumerate(PARES):
        if a not in W or (b and b not in W): continue
        r = []
        for v in sorted(W[a]):
            if v > max(semanas): break
            x = W[a][v]
            if b:
                if not W[b].get(v): continue
                x /= W[b][v]
            r.append(x)
            if len(r) < 40 or v not in out: continue
            m = sum(r[-40:]) / 40
            if llega(a, v) and (not b or llega(b, v)): out[v][q] = int(x < m if sent == 'b' else x > m)
    inv = False; qd = 0
    for v in sorted(curva):
        c = curva[v]
        if c < 0: inv = True
        elif inv and c > 0: inv = False; qd = 52
        rie = 0
        if qd > 0: rie = 1; qd -= 1
        if v in out: out[v][9] = rie
    return out

# ---------------- descargas ----------------
def eodhd(cod, desde, clave):
    try: t = bajar('https://eodhd.com/api/eod/%s?api_token=%s&fmt=json&from=%s' % (cod, clave, desde), intentos=1)
    except Exception as e: raise RuntimeError(str(e).replace(clave, '***'))
    try: o = json.loads(t)
    except Exception: raise RuntimeError('respuesta no válida')
    if not isinstance(o, list): raise RuntimeError('respuesta inesperada')
    return [r for r in o if isinstance(r, dict) and len(str(r.get('date', ''))) == 10]
def fred(serie, desde):
    clave = os.environ.get('FRED_API_KEY', '').strip()
    if clave:
        try:
            t = bajar('https://api.stlouisfed.org/fred/series/observations?series_id=%s&api_key=%s&file_type=json&observation_start=%s' % (serie, clave, desde))
            o = {r['date']: float(r['value']) for r in json.loads(t).get('observations', []) if r.get('value') not in ('', '.', None)}
            if o: return o
        except Exception: pass
    o = {}
    for l in bajar('https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s&cosd=%s' % (serie, desde)).splitlines():
        p = l.strip().split(',')
        if len(p) >= 2 and re.match(r'\d{4}-\d\d-\d\d$', p[0]) and p[1] not in ('', '.'): o[p[0]] = float(p[1])
    if not o: raise RuntimeError('FRED sin datos')
    return o

def main():
    av = []; hny = hoy_ny(); esperado = ant_sesion(hny); clave = os.environ.get('EODHD_API_KEY', '').strip()
    # ---- 1. PC ----
    with open(F_PC, encoding='utf-8') as fh: dpc, spc, ult_pc, gen = leer_pc(fh.read())
    ident = open(F_ID).read().strip() if os.path.exists(F_ID) else ''
    m = re.search(r'[-\w]{25,}', ident); ident = m.group(0) if m else ''     # vale el enlace entero o solo el identificador
    if ident:
        try:
            t = bajar('https://drive.google.com/uc?export=download&id=' + ident); x = leer_pc(t)
            if (x[2], x[3]) > (ult_pc, gen): dpc, spc, ult_pc, gen = x; guardar(F_PC, t); print('PC aceptado:', ult_pc, gen)
        except Exception as e: av.append('No se han podido leer los datos de Anzuelo del PC en Drive (%s). Se usan los últimos aceptados.' % str(e)[:80])
    dult = D(ult_pc)
    # ---- consultas disponibles ----
    ca = leer_json(F_CACHE, {}); hoy_u = ahora_utc().date().isoformat()
    mias = ca.get('uso', {}).get(hoy_u, 0); suyas = leer_json(F_EOD, {}).get('uso', {}).get(hoy_u, 0)
    pre = []
    try:
        with open(F_PRE, newline='') as fh: pre = [p for p in csv.reader(fh)][1:]
    except Exception: av.append('No encuentro los precios de TIMÓN móvil.')
    pre = [p for p in pre if len(p) >= 7 and p[1]]
    reserva = RESERVA if (not pre or D(pre[-1][0]) < esperado) else 0
    libres = lambda: TOPE - reserva - suyas - mias
    # ---- 2. S&P 500 despues del PC ----
    dd = {D(k): v for k, v in ca.get('dias', {}).items() if D(k) > dult}
    def pend(): return dult < esperado and not (esperado in dd and all(v[2] == 'eodhd' for v in dd.values()))
    if pend() and clave and libres() > 0:
        mias += 1
        try:
            for r in eodhd('GSPC.INDX', (dult - 5 * UN).isoformat(), clave):
                d, c, l = D(r['date']), r.get('close'), r.get('low')
                if d > dult and d < hny and c and l and 0 < float(l) <= float(c) * 1.0001: dd[d] = [float(c), min(float(l), float(c)), 'eodhd']
        except Exception as e: av.append('EODHD no ha dado el S&P 500 a Anzuelo (%s).' % str(e)[:70])
    for p in pre:
        d = D(p[0])
        if dult < d < hny and d not in dd: dd[d] = [float(p[1]), float(p[1]), 'timon']
    if any(v[2] == 'timon' for v in dd.values()): av.append('Falta el mínimo del día en: ' + ', '.join(es(d)[:5] for d in sorted(dd) if dd[d][2] == 'timon')[:60] + '. El −10 % se mira con el cierre hasta que llegue.')
    dias = dict(dpc); dias.update({d: (v[0], v[1]) for d, v in dd.items()})
    F = sorted(dias); prev = dias[F[-min(len(F), len(dd) + 1)]][0]
    for d in sorted(dd):
        if abs(dias[d][0] / prev - 1) > 0.25: raise RuntimeError('cierre del S&P 500 imposible el %s' % es(d))
        prev = dias[d][0]
    # ---- 3. termometro de las semanas que no trae el PC ----
    R0 = motor(dias, {}); us = R0['ult_ses']
    notas = {v: x[0] for v, x in spc.items()}; origen = {v: 'PC' for v in notas}
    hechas = {D(k): x for k, x in ca.get('hechas', {}).items()}               # notas completas ya calculadas aqui: no se recalculan
    for v, e in hechas.items():
        if v not in notas or min(notas[v]) < 0: notas[v] = e; origen[v] = 'móvil'
    sem = [v for v in R0['cerradas'] if (v not in notas or min(notas[v]) < 0) and v > hny - 330 * UN]
    ser = {k: {D(a): b for a, b in s.items()} for k, s in ca.get('series', {}).items()}
    curva = {v: x[1] for v, x in spc.items() if x[1] is not None}
    for k, x in ca.get('curva', {}).items(): curva.setdefault(D(k), x)
    propias = {}
    if sem:
        falt = us[max(sem)]; fallos = []
        for k, (cod, aj) in CODIGOS.items():
            if ser.get(k) and max(ser[k]) >= falt: continue
            if not clave or libres() <= 0: fallos.append(k); continue
            mias += 1
            try:
                s = {}
                for r in eodhd(cod, (hny - 364 * UN).isoformat(), clave):
                    x = r.get('adjusted_close') if aj else r.get('close')
                    if x and float(x) > 0 and D(r['date']) < hny: s[D(r['date'])] = float(x)
                if s: ser[k] = s
                if not s or max(s) < falt: fallos.append(k)
            except Exception as e: fallos.append(k); print('EODHD', cod, str(e)[:90])
        try:
            t10, t3 = fred('DGS10', (min(sem) - 21 * UN).isoformat()), fred('DTB3', (min(sem) - 21 * UN).isoformat())
            x = {}
            for d in sorted(set(t10) & set(t3)):
                if D(d) < hny: x[vie(D(d))] = t10[d] - t3[d]
            for v in sem:
                if v in x: curva[v] = x[v]
        except Exception as e: av.append('Sin tipos de FRED para el termómetro (%s).' % str(e)[:60])
        spy = {D(p[0]): float(p[5]) for p in pre if p[5] and D(p[0]) > hny - 420 * UN}
        propias = termometro(ser, spy, curva, sem, us)
        for v, e in propias.items():
            if v in notas: e = [a if a >= 0 else b for a, b in zip(notas[v], e)]     # lo que trae el PC manda
            notas[v] = e; origen[v] = 'móvil'
            if min(e) >= 0: hechas[v] = e
    # comparacion con las notas que calculo el movil antes de llegar las del PC
    hm = ca.get('notas', {})
    for v, e in propias.items():
        if min(e) >= 0 and v not in spc: hm[v.isoformat()] = sum(e)
    hm = {k: x for k, x in hm.items() if D(k) > hny - 60 * UN}
    for k, x in sorted(hm.items()):
        v = D(k)
        if origen.get(v) == 'PC' and min(notas[v]) >= 0 and sum(notas[v]) != x: av.append('Termómetro del %s: el móvil calculó %d y el PC %d. Manda el PC.' % (es(v)[:5], x, sum(notas[v])))
    guardar(F_CACHE, json.dumps(dict(uso={hoy_u: mias}, dias={d.isoformat(): v for d, v in sorted(dd.items())},
            series={k: {a.isoformat(): b for a, b in sorted(s.items())} for k, s in ser.items()} if any(min(notas[v]) < 0 for v in sem) else {}, notas=hm,
            hechas={v.isoformat(): e for v, e in sorted(hechas.items()) if v not in spc or min(spc[v][0]) < 0},
            curva={v.isoformat(): x for v, x in sorted(curva.items()) if v not in spc or spc[v][1] is None})))
    # ---- 4. senales y orden ----
    r = motor(dias, notas); op = r['ops'][-1] if r['ops'] else None; orden, cl = 'ESPERAR', ''
    s = dict(tipo='', senal='', prevista='', ext='')
    if op:
        nueva = op['senal'] > D(FIN_ESTUDIO); s = dict(tipo=NOM[op['tipo']], senal=op['senal'].isoformat(), prevista=op['prevista'].isoformat(), ext='')
        if op['ext']: s['ext'] = 'Última señal estando comprado: %s, el %s. La venta pasa al %s.' % (NOM[op['ext'][-1][1]], es(op['ext'][-1][0]), es(op['prevista']))
        if esperado < op['prevista'] and r['ultimo'] < op['prevista']:
            orden = 'COMPRAR' if nueva else 'MANTENER'; cl = 'COMPRAR|' + s['senal']
        elif nueva: orden = 'VENDER'; cl = 'VENDER|' + s['prevista']
    fil = []
    if r['ur']: fil.append(['Caída rápida', '−15 %% en %d días: %s' % (r['ur']['dias'], 'compra' if r['ur']['compra'] else 'no compra (caída larga)'), 'el ' + es(r['ur']['dia'])])
    else:
        lim = r['dia_max'] + CORTE * UN
        if r['ultimo'] >= lim: fil.append(['Caída rápida', 'Ya no puede salir', 'han pasado los 95 días'])
        else: fil.append(['Caída rápida', 'S&P 500 en %s o menos' % ent(int(0.85 * r['max'])), 'hasta el %s (faltan %s puntos)' % (es(lim), ent(r['cierre'] - 0.85 * r['max']))])
    uv = r['cerradas'][-1]; e = notas.get(uv); fal = [INDIC[k] for k in range(10) if e[k] < 0] if e else INDIC
    ahora = 'Falta la nota del %s' % es(uv) if fal else 'Nota del %s: %d de 10' % (es(uv)[:5], sum(e))
    if fal:
        av.append('Termómetro: falta la nota del %s (%s). Se vuelve a pedir en la próxima lectura. Las otras dos señales funcionan.' % (es(uv), ', '.join(fal) if len(fal) < 5 else '%d datos' % len(fal)))
    u = r['ut']
    if u and u['faltan']: fil.append(['Termómetro', 'Sin lectura el %s' % es(u['dia']), ahora])
    elif u: fil.append(['Termómetro', 'Marcó %d el %s: %s' % (u['nota'], es(u['dia'])[:5], 'compra' if u['compra'] else 'no compra'), ahora])
    else: fil.append(['Termómetro', 'S&P 500 en %s y nota de 4 o menos' % ent(int(0.9 * r['max'])), ahora])
    pri = r['um'] + 7 * SEM_SIN * UN
    if vie(r['ultimo']) + 7 * UN < pri: fil.append(['Salida del bache', 'No antes del ' + es(pri), ''])
    else: fil.append(['Salida del bache', 'S&P 500 en %s o más' % ent(-(-r['max_sem'] // 1)), 'al cierre de la semana, desde el ' + es(pri)])
    if r['ultimo'] < esperado: av.append('Faltan los datos del %s. Se vuelven a pedir en la próxima lectura.' % es(esperado))
    sal = dict(version='3.4', actualizado=ahora_utc().strftime('%Y-%m-%d %H:%M UTC'), ultimo=r['ultimo'].isoformat(), esperado=esperado.isoformat(), pc=ult_pc,
               orden=orden, clave=cl, **s, filas=fil, avisos=av, consultas=mias, nota=None if fal else sum(e), nota_semana=uv.isoformat(), nota_origen=origen.get(uv, ''), error='')
    guardar(F_SAL, json.dumps(sal, ensure_ascii=False)); print(json.dumps(sal, ensure_ascii=False)); return sal

if __name__ == '__main__':
    try: main()
    except Exception as e:
        traceback.print_exc()
        a = leer_json(F_SAL, {}); a['error'] = str(e)[:160]; guardar(F_SAL, json.dumps(a, ensure_ascii=False))
