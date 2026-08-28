let extractedProduct = null;

const $ = (selector) => document.querySelector(selector);

const elements = {
  url: $("#productUrl"),
  extractButton: $("#extractButton"),
  extractButtonText: $("#extractButton .button-text"),
  spinner: $("#extractButton .spinner"),
  status: $("#status"),
  result: $("#result"),

  mainImage: $("#mainImage"),
  brand: $("#brand"),
  productName: $("#productName"),
  seller: $("#seller"),
  currentPrice: $("#currentPrice"),
  normalPrice: $("#normalPrice"),
  discount: $("#discount"),
  productBadges: $("#productBadges"),

  summary: $("#summary"),
  specifications: $("#specifications"),
  description: $("#description"),
  images: $("#images"),
  variantsTable: $("#variantsTable"),
  variantInfo: $("#variantInfo"),

  copyJsonButton: $("#copyJsonButton"),
  downloadJsonButton: $("#downloadJsonButton"),
  downloadCsvButton: $("#downloadCsvButton"),
  resetButton: $("#resetButton"),
  toggleJsonButton: $("#toggleJsonButton"),
  jsonOutput: $("#jsonOutput")
};


function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}


function formatPrice(value, currency = "PEN") {
  if (value === null || value === undefined || value === "") {
    return "";
  }

  const prefix = currency === "PEN" ? "S/ " : `${currency} `;

  return prefix + Number(value).toLocaleString("es-PE", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2
  });
}


function setStatus(message = "", type = "") {
  elements.status.className = "status";

  if (type) {
    elements.status.classList.add(type);
  }

  elements.status.textContent = message;
}


function setLoading(isLoading) {
  elements.extractButton.disabled = isLoading;
  elements.spinner.classList.toggle("hidden", !isLoading);

  elements.extractButtonText.textContent = isLoading
    ? "Extrayendo..."
    : "Extraer producto";
}


function createTable(rows) {
  if (!rows || rows.length === 0) {
    return "<p class='muted'>No se encontró información disponible.</p>";
  }

  const body = rows
    .map(([name, value]) => {
      const printableValue =
        typeof value === "object"
          ? JSON.stringify(value)
          : String(value ?? "");

      return `
        <tr>
          <th>${escapeHtml(name)}</th>
          <td>${escapeHtml(printableValue)}</td>
        </tr>
      `;
    })
    .join("");

  return `
    <div class="table-wrapper">
      <table class="data-table">
        <tbody>${body}</tbody>
      </table>
    </div>
  `;
}


function getVariantAttributeText(attributes = {}) {
  const ignoredKeys = [
    "specifications",
    "topSpecifications",
    "measurement",
    "sizeChart"
  ];

  const usable = Object.entries(attributes)
    .filter(([key, value]) => {
      return (
        !ignoredKeys.includes(key) &&
        value !== null &&
        value !== "" &&
        !Array.isArray(value) &&
        typeof value !== "object"
      );
    })
    .map(([key, value]) => `${key}: ${value}`);

  return usable.join(" | ");
}


function renderOverview(product) {
  elements.brand.textContent = product.brand || "Sin marca";
  elements.productName.textContent = product.name || "Producto sin nombre";

  const sellerDetails = [
    product.seller?.name ? `Vendido por: ${product.seller.name}` : "",
    product.seller?.business_name
      ? `Razón social: ${product.seller.business_name}`
      : "",
    product.seller?.ruc ? `RUC: ${product.seller.ruc}` : ""
  ].filter(Boolean);

  elements.seller.textContent = sellerDetails.join(" · ");

  const mainImage =
    product.images?.[0]?.thumbnail ||
    product.images?.[0]?.original ||
    "https://media.falabella.com/FalabellaPEAndCO/NoImage/public";

  elements.mainImage.src = mainImage;

  elements.currentPrice.textContent = formatPrice(
    product.prices?.current,
    product.prices?.currency
  );

  elements.normalPrice.textContent = formatPrice(
    product.prices?.normal,
    product.prices?.currency
  );

  if (product.prices?.discount_percent) {
    elements.discount.textContent = product.prices.discount_percent;
    elements.discount.classList.remove("hidden");
  } else {
    elements.discount.classList.add("hidden");
  }

  elements.productBadges.innerHTML = "";

  const labels = product.shipping_labels || [];

  labels.forEach((label) => {
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = String(label.label || "")
      .replace(/<[^>]*>/g, "")
      .trim();

    elements.productBadges.appendChild(badge);
  });
}


function renderSummary(product) {
  const summaryRows = [
    ["ID producto", product.product_id],
    ["SKU principal", product.primary_variant_id],
    ["Marca", product.brand],
    ["Tipo de producto", product.product_type],
    ["Publicado", product.published ? "Sí" : "No"],
    ["Categoría", product.category?.name],
    ["Categoría GSC", product.category?.gsc_category_id],
    ["Tiene variantes", product.has_variants ? "Sí" : "No"],
    ["Cantidad de variantes", product.variant_count],
    ["Atributos de variantes", (product.variant_attributes || []).join(", ")],
    [
      "Precio CMR",
      formatPrice(product.prices?.cmr, product.prices?.currency)
    ],
    [
      "Puntos CMR",
      product.variants?.[0]?.cmr_points ?? "No disponible"
    ],
    ["Fecha de extracción", product.retrieved_at]
  ];

  elements.summary.innerHTML = createTable(summaryRows);
}


function renderSpecifications(product) {
  const specifications = product.specifications || [];

  const rows = specifications.map((item) => [
    item.name || "Sin nombre",
    item.value || ""
  ]);

  elements.specifications.innerHTML = createTable(rows);
}


function renderDescription(product) {
  elements.description.textContent =
    product.description_text ||
    product.description_short ||
    "No se encontró una descripción para este producto.";
}


function renderImages(product) {
  const images = product.images || [];

  if (!images.length) {
    elements.images.innerHTML =
      "<p class='muted'>No se encontraron imágenes.</p>";
    return;
  }

  elements.images.innerHTML = images
    .map((image, index) => {
      const thumbnail = image.thumbnail || image.original;
      const original = image.original || thumbnail;

      return `
        <article class="image-item">
          <a href="${escapeHtml(original)}" target="_blank" rel="noopener noreferrer">
            <img
              src="${escapeHtml(thumbnail)}"
              alt="Imagen ${index + 1} del producto"
              loading="lazy"
            >
          </a>

          <a href="${escapeHtml(original)}" target="_blank" rel="noopener noreferrer">
            Abrir imagen original
          </a>
        </article>
      `;
    })
    .join("");
}


function renderVariants(product) {
  const variants = product.variants || [];

  elements.variantInfo.textContent = product.has_variants
    ? `Se detectaron ${product.variant_count} variantes.`
    : "El producto contiene una única variante o SKU.";

  if (!variants.length) {
    elements.variantsTable.innerHTML = `
      <tbody>
        <tr>
          <td>No se encontraron variantes.</td>
        </tr>
      </tbody>
    `;

    return;
  }

  const headers = [
    "SKU",
    "Nombre",
    "Precio actual",
    "Precio normal",
    "Precio CMR",
    "Puntos CMR",
    "Atributos",
    "Stock / compra",
    "Imágenes"
  ];

  const head = `
    <thead>
      <tr>
        ${headers.map((item) => `<th>${escapeHtml(item)}</th>`).join("")}
      </tr>
    </thead>
  `;

  const body = variants
    .map((variant) => {
      const current = formatPrice(
        variant.prices?.current,
        variant.prices?.currency
      );

      const normal = formatPrice(
        variant.prices?.normal,
        variant.prices?.currency
      );

      const cmr = formatPrice(
        variant.prices?.cmr,
        variant.prices?.currency
      );

      const purchaseable =
        variant.availability?.purchaseable === true
          ? "Disponible"
          : variant.availability?.purchaseable === false
            ? "No disponible"
            : "Sin dato";

      return `
        <tr>
          <td>${escapeHtml(variant.sku)}</td>
          <td>${escapeHtml(variant.name)}</td>
          <td>${escapeHtml(current)}</td>
          <td>${escapeHtml(normal)}</td>
          <td>${escapeHtml(cmr)}</td>
          <td>${escapeHtml(variant.cmr_points ?? "")}</td>
          <td>${escapeHtml(getVariantAttributeText(variant.attributes))}</td>
          <td>${escapeHtml(purchaseable)}</td>
          <td>${escapeHtml(variant.images?.length || 0)}</td>
        </tr>
      `;
    })
    .join("");

  elements.variantsTable.innerHTML = head + `<tbody>${body}</tbody>`;
}


function renderProduct(product) {
  renderOverview(product);
  renderSummary(product);
  renderSpecifications(product);
  renderDescription(product);
  renderImages(product);
  renderVariants(product);

  elements.jsonOutput.textContent = JSON.stringify(product, null, 2);

  elements.result.classList.remove("hidden");
  elements.result.scrollIntoView({
    behavior: "smooth",
    block: "start"
  });
}


async function extractProduct() {
  const url = elements.url.value.trim();

  if (!url) {
    setStatus("Pega un enlace de producto antes de continuar.", "error");
    return;
  }

  if (!url.includes("falabella.com.pe")) {
    setStatus(
      "Ingresa un enlace válido de Falabella Perú.",
      "error"
    );
    return;
  }

  try {
    setLoading(true);
    setStatus("Descargando y procesando la página del producto...");

    const response = await fetch("/api/extract", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ url })
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail || "No fue posible extraer el producto."
      );
    }

    extractedProduct = data;
    renderProduct(data);

    setStatus("Producto extraído correctamente.", "success");
  } catch (error) {
    console.error(error);

    setStatus(
      error.message ||
      "Ocurrió un problema al extraer el producto.",
      "error"
    );
  } finally {
    setLoading(false);
  }
}


function downloadFile(content, filename, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const objectUrl = URL.createObjectURL(blob);

  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;

  document.body.appendChild(link);
  link.click();
  link.remove();

  URL.revokeObjectURL(objectUrl);
}


function downloadJson() {
  if (!extractedProduct) {
    setStatus("Primero extrae un producto.", "error");
    return;
  }

  const content = JSON.stringify(extractedProduct, null, 2);
  const filename = `falabella_${extractedProduct.product_id || "producto"}.json`;

  downloadFile(content, filename, "application/json");
}


function csvEscape(value) {
  const text = String(value ?? "");

  return `"${text.replaceAll('"', '""')}"`;
}


function downloadVariantsCsv() {
  if (!extractedProduct) {
    setStatus("Primero extrae un producto.", "error");
    return;
  }

  const headers = [
    "product_id",
    "product_name",
    "brand",
    "sku",
    "variant_name",
    "current_price",
    "normal_price",
    "cmr_price",
    "currency",
    "cmr_points",
    "attributes",
    "purchaseable",
    "image_count"
  ];

  const rows = (extractedProduct.variants || []).map((variant) => [
    extractedProduct.product_id,
    extractedProduct.name,
    extractedProduct.brand,
    variant.sku,
    variant.name,
    variant.prices?.current,
    variant.prices?.normal,
    variant.prices?.cmr,
    variant.prices?.currency,
    variant.cmr_points,
    getVariantAttributeText(variant.attributes),
    variant.availability?.purchaseable,
    variant.images?.length || 0
  ]);

  const csv = [
    headers.map(csvEscape).join(","),
    ...rows.map((row) => row.map(csvEscape).join(","))
  ].join("\n");

  const filename =
    `falabella_variantes_${extractedProduct.product_id || "producto"}.csv`;

  downloadFile(
    "\uFEFF" + csv,
    filename,
    "text/csv;charset=utf-8"
  );
}


async function copyJson() {
  if (!extractedProduct) {
    setStatus("Primero extrae un producto.", "error");
    return;
  }

  try {
    await navigator.clipboard.writeText(
      JSON.stringify(extractedProduct, null, 2)
    );

    setStatus("JSON copiado al portapapeles.", "success");
  } catch {
    setStatus(
      "No fue posible copiar automáticamente el JSON.",
      "error"
    );
  }
}


function resetApp() {
  extractedProduct = null;

  elements.url.value = "";
  elements.result.classList.add("hidden");
  elements.jsonOutput.classList.add("hidden");
  elements.toggleJsonButton.textContent = "Ver JSON completo";

  setStatus("");
  window.scrollTo({
    top: 0,
    behavior: "smooth"
  });
}


function toggleJson() {
  const currentlyHidden = elements.jsonOutput.classList.contains("hidden");

  elements.jsonOutput.classList.toggle("hidden");
  elements.toggleJsonButton.textContent = currentlyHidden
    ? "Ocultar JSON completo"
    : "Ver JSON completo";
}


elements.extractButton.addEventListener("click", extractProduct);

elements.url.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    extractProduct();
  }
});

elements.downloadJsonButton.addEventListener("click", downloadJson);
elements.downloadCsvButton.addEventListener("click", downloadVariantsCsv);
elements.copyJsonButton.addEventListener("click", copyJson);
elements.resetButton.addEventListener("click", resetApp);
elements.toggleJsonButton.addEventListener("click", toggleJson);

document.querySelectorAll(".quick-link").forEach((button) => {
  button.addEventListener("click", () => {
    elements.url.value = button.dataset.url || "";
    extractProduct();
  });
});