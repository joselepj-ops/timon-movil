// ANZUELO en TIMON movil 3.4. Pinta datos/anzuelo.json en su recuadro. Si algo falla aqui, TIMON no se entera.
(function () {
  var CL = 'anzuelo_leidas_v1', J = null;
  var DI = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
  function caja() { return document.getElementById('anzuelo'); }
  function leidas() { try { return JSON.parse(localStorage.getItem(CL) || '{}'); } catch (e) { return {}; } }
  function dia(s) { var p = s.split('-'); return new Date(+p[0], +p[1] - 1, +p[2], 12); }
  function fe(s) { return s.slice(8, 10) + '/' + s.slice(5, 7) + '/' + s.slice(0, 4); }
  function fd(s) { return DI[dia(s).getDay()] + ' ' + s.slice(8, 10) + '/' + s.slice(5, 7); }
  function dias(s) { var h = new Date(); h.setHours(12, 0, 0, 0); return Math.round((dia(s) - h) / 864e5); }
  function poner(col, ico, txt, cu, extra) {
    caja().innerHTML = '<h2>ANZUELO · dinero aparte</h2><div class="caja" style="border-color:' + col + '"><div class="nom">Nasdaq-100 (ETF)</div><div class="ord" style="color:' + col + '">' + ico + ' ' + txt + '</div><div class="cu">' + cu + '</div>' + (extra || '') + '</div>';
  }
  function sinDatos(m) { poner('#999', '⚠️', 'SIN DATOS', 'Anzuelo no tiene datos' + (m ? ' (' + m + ')' : '') + '. TIMÓN no se ve afectado.'); }
  function pintar() {
    if (!J || !J.orden) return sinDatos(J && J.error);
    if (dias(J.ultimo) < -10) return sinDatos('los últimos son del ' + fe(J.ultimo));
    var o = J.orden, l = leidas(), x = '', bt = '<button onclick="anzueloLeido()">Marcar como leído</button>';
    if (o == 'COMPRAR' && l[J.clave]) o = 'MANTENER';
    if (o == 'VENDER' && l[J.clave]) o = 'ESPERAR';
    var av = '';
    if (J.error) av += '<div class="amar">Anzuelo no se ha podido actualizar en la última lectura (' + J.error + '). Lo de abajo es de la anterior.</div>';
    (J.avisos || []).forEach(function (a) { av += '<div class="amar">' + a + '</div>'; });
    if (o == 'COMPRAR') poner('#1565c0', '🔵', o, 'Señal: <b>' + J.tipo + '</b>, del ' + fd(J.senal) + '. Compra el ETF en la próxima sesión.', '<div class="al"><b>Venta prevista:</b> ' + fe(J.prevista) + (J.ext ? '<br>' + J.ext : '') + '</div>' + bt);
    else if (o == 'MANTENER') { var s = Math.max(0, Math.round(dias(J.prevista) / 7)); poner('#0a7a2f', '🟢', o, 'No hagas nada hasta la venta.', '<div class="al"><b>Vender el ' + fe(J.prevista) + '</b> (faltan ' + s + ' semanas)' + (J.ext ? '<br>' + J.ext : '') + '</div>'); }
    else if (o == 'VENDER') poner('#b00020', '🔴', o, 'Las 78 semanas se cumplieron el ' + fe(J.prevista) + '. Vende en la próxima sesión.', bt);
    else {
      (J.filas || []).forEach(function (f) { x += '<tr><td><b>' + f[0] + '</b></td><td class="v">' + f[1] + (f[2] ? '<br>' + f[2] : '') + '</td></tr>'; });
      poner('#666', '⚪', 'ESPERAR', 'No hay ninguna señal. No hagas nada.', '<table style="margin-top:8px">' + x + '</table>');
    }
    caja().insertAdjacentHTML('beforeend', av + '<div class="f">Anzuelo: datos hasta el ' + fd(J.ultimo) + '. PC hasta el ' + fd(J.pc) + '. Lo que marques aquí no pasa al PC.</div>');
  }
  window.anzueloLeido = function () {
    var l = leidas(); l[J.clave] = 1;
    try { localStorage.setItem(CL, JSON.stringify(l)); } catch (e) { alert('No se ha podido guardar en el móvil: ' + e); return; }
    pintar();
  };
  fetch('datos/anzuelo.json?t=' + Date.now(), { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('aún no se ha hecho ninguna lectura'); return r.json(); })
    .then(function (j) { J = j; pintar(); }).catch(function (e) { try { sinDatos(e.message); } catch (z) {} });
})();
