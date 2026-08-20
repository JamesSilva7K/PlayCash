/**
 * app_loader.js — Carregador dinâmico de dados do app
 * =====================================================
 * Lê os dados injetados pelo servidor (window.__APP_DATA__)
 * e atualiza o DOM sem alterar a estrutura do index.html.
 *
 * Os dados vêm do servidor via variável global — sem fetch,
 * sem query params expostos, sem banco de dados.
 */

(function () {
  "use strict";

  // Dados injetados pelo servidor Flask ao servir a página
  var data = window.__APP_DATA__;

  // Se não há dados (acesso direto ao index.html sem token), não faz nada
  if (!data || !data.appName) return;

  /**
   * Substitui atributo src em todos os elementos que correspondem ao seletor
   */
  function setImages(newSrc) {
    var imgs = document.querySelectorAll("img.T75of");
    for (var i = 0; i < imgs.length; i++) {
      imgs[i].src = newSrc;
    }
  }

  /**
   * Atualiza todos os links de download na página
   */
  function setDownloadLinks(url) {
    // Botão instalar principal
    var installLinks = document.querySelectorAll('a[href*="BurladorYoshi"], .VfPpkd-RLmnJb[href], a.VfPpkd-RLmnJb');
    for (var i = 0; i < installLinks.length; i++) {
      installLinks[i].href = url;
    }

    // Todos os <a> que apontavam para o APK antigo (catch-all seguro)
    var allLinks = document.querySelectorAll("a[href]");
    for (var j = 0; j < allLinks.length; j++) {
      var href = allLinks[j].getAttribute("href") || "";
      if (href.indexOf(".apk") !== -1 || href.indexOf("/download") !== -1) {
        allLinks[j].href = url;
      }
    }
  }

  /**
   * Atualiza o título e o h1 da página com o nome do app
   */
  function setAppName(name) {
    // <title>
    var titleEl = document.getElementById("main-title");
    if (titleEl) titleEl.textContent = name + " - Google Play";

    // <h1> com o nome do app
    var h1spans = document.querySelectorAll(".Fd93Bb span, h1 span");
    for (var i = 0; i < h1spans.length; i++) {
      h1spans[i].textContent = name;
    }

    // Meta og:image
    var ogImg = document.querySelector('meta[property="og:image"]');
    if (ogImg && data.imgUrl) ogImg.setAttribute("content", data.imgUrl);
  }

  /**
   * Exibir contador de expiração discreto (opcional — remove se não quiser)
   */
  function showExpiryNotice(seconds) {
    if (!seconds || seconds <= 0) return;
    // Não exibe nada para o lead — apenas registra internamente
    // (remove este bloco se não quiser nenhum log)
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    console.info("[AppLoader] Link válido por " + h + "h " + m + "min");
  }

  // ─── Aplicar atualizações ───────────────────────────────────

  // Atualiza imagens
  if (data.imgUrl) {
    setImages(data.imgUrl);
  }

  // Atualiza links de download
  if (data.downloadUrl) {
    setDownloadLinks(data.downloadUrl);
  }

  // Atualiza nome do app
  if (data.appName) {
    setAppName(data.appName);
  }

  // Log de expiração
  showExpiryNotice(data.expiresIn);

})();
