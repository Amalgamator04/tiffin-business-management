
import { chromium } from "playwright";
import { mkdir, rename, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

// --------------------------------------------------
// CONFIGURATION
// --------------------------------------------------

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const BASE_URL =
  process.env.DEMO_BASE_URL || "http://127.0.0.1:5173";

const USERNAME = process.env.DEMO_USERNAME;
const PASSWORD = process.env.DEMO_PASSWORD;

const OUTPUT_DIR = path.join(
  __dirname,
  "../artifacts/demo-recording"
);

const SETTINGS = {
  width: 1440,
  height: 1000,

  slowMo: 120,

  pagePause: 1800,
  sectionPause: 1100,
  cursorPause: 650,

  verticalStep: 450,
  horizontalStep: 350,

  zoomLevels: [1.04, 1.08, 1.12],

  maxHeadings: 8,
  maxCards: 12,
  maxTableRows: 10,
  maxChartPoints: 20,
};

// Change these names only if your sidebar labels are different.
const PAGES = [
  "Customers",
  "Daily Orders",
  "Billing",
  "Unpaid Bills",
  "Payments",
  "Reports",
  "Settings",
];

// --------------------------------------------------
// HELPERS
// --------------------------------------------------

const sleep = (ms) =>
  new Promise((resolve) => setTimeout(resolve, ms));

async function safeWait(page, ms = SETTINGS.pagePause) {
  await page.waitForTimeout(ms);
}

async function settle(page) {
  try {
    await page.waitForLoadState("domcontentloaded", {
      timeout: 5000,
    });
  } catch {}

  await safeWait(page, SETTINGS.pagePause);
}

async function logPageErrors(page) {
  page.on("pageerror", (error) => {
    console.error("Browser page error:", error.message);
  });

  page.on("console", (message) => {
    if (message.type() === "error") {
      console.error("Browser console error:", message.text());
    }
  });
}

// --------------------------------------------------
// VISIBLE CINEMATIC CURSOR
// --------------------------------------------------

async function setupCinemaCursor(page) {
  await page.evaluate(() => {
    if (document.querySelector("#cinema-cursor")) return;

    const cursor = document.createElement("div");

    cursor.id = "cinema-cursor";

    Object.assign(cursor.style, {
      position: "fixed",
      top: "0",
      left: "0",
      width: "18px",
      height: "18px",
      borderRadius: "50%",
      border: "2px solid white",
      background: "rgba(20, 92, 69, 0.9)",
      boxShadow:
        "0 0 0 5px rgba(20, 92, 69, 0.20), 0 2px 8px rgba(0,0,0,0.35)",
      zIndex: "2147483647",
      pointerEvents: "none",
      transform: "translate(-50%, -50%)",
      transition: "left 0.12s ease, top 0.12s ease",
    });

    document.body.appendChild(cursor);
  });
}

async function moveCinemaCursor(
  page,
  x,
  y,
  pause = SETTINGS.cursorPause
) {
  const viewport = page.viewportSize();

  if (!viewport) return;

  x = Math.max(5, Math.min(x, viewport.width - 5));
  y = Math.max(5, Math.min(y, viewport.height - 5));

  await page.mouse.move(x, y, { steps: 18 });

  await page.evaluate(({ x, y }) => {
    const cursor = document.querySelector("#cinema-cursor");

    if (cursor) {
      cursor.style.left = `${x}px`;
      cursor.style.top = `${y}px`;
    }
  }, { x, y });

  await safeWait(page, pause);
}

// --------------------------------------------------
// HIGHLIGHT ELEMENTS
// --------------------------------------------------

async function highlightElement(locator) {
  try {
    await locator.evaluate((element) => {
      element.dataset.previousOutline =
        element.style.outline || "";

      element.dataset.previousOffset =
        element.style.outlineOffset || "";

      element.style.outline = "2px solid #3A9B79";
      element.style.outlineOffset = "4px";
      element.style.transition = "outline 0.3s ease";
    });

    await safeWait(locator.page(), 500);

    await locator.evaluate((element) => {
      element.style.outline =
        element.dataset.previousOutline || "";

      element.style.outlineOffset =
        element.dataset.previousOffset || "";

      delete element.dataset.previousOutline;
      delete element.dataset.previousOffset;
    });
  } catch {}
}

// --------------------------------------------------
// CAMERA FOCUS
// --------------------------------------------------

async function cameraFocus(locator) {
  try {
    if (!(await locator.isVisible())) return;

    await locator.scrollIntoViewIfNeeded();

    const box = await locator.boundingBox();

    if (!box) return;

    const page = locator.page();

    await moveCinemaCursor(
      page,
      box.x + box.width / 2,
      box.y + box.height / 2,
      900
    );

    await highlightElement(locator);
  } catch {}
}

// --------------------------------------------------
// ZOOM EFFECT
// --------------------------------------------------

async function zoomShot(page, level) {
  try {
    await page.evaluate((zoom) => {
      document.documentElement.style.zoom = String(zoom);
    }, level);

    await safeWait(page, 1200);
  } catch {}
}

async function resetZoom(page) {
  await page.evaluate(() => {
    document.documentElement.style.zoom = "1";
  });

  await safeWait(page, 500);
}

// --------------------------------------------------
// VERTICAL SCROLL TOUR
// --------------------------------------------------

async function verticalTour(page) {
  console.log("Performing vertical cinematic scroll...");

  await resetZoom(page);

  const dimensions = await page.evaluate(() => ({
    height: document.documentElement.scrollHeight,
    viewport: window.innerHeight,
  }));

  const maxScroll = Math.max(
    0,
    dimensions.height - dimensions.viewport
  );

  for (
    let position = 0;
    position <= maxScroll;
    position += SETTINGS.verticalStep
  ) {
    await page.evaluate((y) => {
      window.scrollTo({
        top: y,
        behavior: "smooth",
      });
    }, position);

    await safeWait(page, 1000);
  }

  await page.evaluate(() => {
    window.scrollTo({
      top: 0,
      behavior: "smooth",
    });
  });

  await safeWait(page, 900);
}

// --------------------------------------------------
// HORIZONTAL TABLE / CONTENT TOUR
// --------------------------------------------------

async function horizontalTour(page) {
  console.log("Exploring horizontal content...");

  const scrollableElements = await page.locator("body *").evaluateAll(
    (elements) => {
      return elements
        .filter((element) => {
          const style = window.getComputedStyle(element);

          return (
            element.scrollWidth > element.clientWidth + 80 &&
            element.clientWidth > 150 &&
            (
              style.overflowX === "auto" ||
              style.overflowX === "scroll" ||
              element.scrollWidth > element.clientWidth + 150
            )
          );
        })
        .slice(0, 8)
        .map((element) => {
          const rect = element.getBoundingClientRect();

          return {
            left: rect.left,
            top: rect.top,
            width: rect.width,
            height: rect.height,
            maxScroll:
              element.scrollWidth - element.clientWidth,
          };
        });
    }
  );

  for (const element of scrollableElements) {
    if (element.maxScroll <= 0) continue;

    const y = element.top + element.height / 2;

    await moveCinemaCursor(
      page,
      element.left + 30,
      y,
      400
    );

    for (
      let position = 0;
      position <= element.maxScroll;
      position += SETTINGS.horizontalStep
    ) {
      await page.evaluate((data) => {
        const candidates = Array.from(
          document.querySelectorAll("body *")
        );

        const target = candidates.find((element) => {
          const rect = element.getBoundingClientRect();

          return (
            Math.abs(rect.left - data.left) < 5 &&
            Math.abs(rect.top - data.top) < 5 &&
            element.scrollWidth - element.clientWidth >=
              data.maxScroll - 5
          );
        });

        if (target) {
          target.scrollTo({
            left: data.position,
            behavior: "smooth",
          });
        }
      }, {
        ...element,
        position,
      });

      await safeWait(page, 700);
    }

    await safeWait(page, 500);
  }
}

// --------------------------------------------------
// CHART / GRAPH EXPLORATION
// --------------------------------------------------

async function hoverChartsAndData(page) {
  console.log("Exploring graphs and chart points...");

  const chartSelectors = [
    ".recharts-wrapper",
    ".recharts-responsive-container",
    ".apexcharts-canvas",
    ".chart-container",
    "[class*='chart']",
    "canvas",
  ];

  const visited = new Set();

  for (const selector of chartSelectors) {
    const charts = page.locator(selector);

    const count = Math.min(
      await charts.count(),
      12
    );

    for (let i = 0; i < count; i++) {
      const chart = charts.nth(i);

      try {
        const box = await chart.boundingBox();

        if (
          !box ||
          box.width < 120 ||
          box.height < 80
        ) {
          continue;
        }

        const key = [
          Math.round(box.x),
          Math.round(box.y),
          Math.round(box.width),
          Math.round(box.height),
        ].join("-");

        if (visited.has(key)) continue;

        visited.add(key);

        await chart.scrollIntoViewIfNeeded();

        const updatedBox = await chart.boundingBox();

        if (!updatedBox) continue;

        await moveCinemaCursor(
          page,
          updatedBox.x + updatedBox.width * 0.15,
          updatedBox.y + updatedBox.height * 0.5,
          700
        );

        // Hover real chart points and bars.
        const points = chart.locator(
          "circle, .recharts-dot, .apexcharts-marker, [data-point], .recharts-bar-rectangle"
        );

        const pointCount = Math.min(
          await points.count(),
          SETTINGS.maxChartPoints
        );

        if (pointCount > 0) {
          for (let p = 0; p < pointCount; p++) {
            try {
              const point = points.nth(p);

              if (!(await point.isVisible())) continue;

              const pointBox = await point.boundingBox();

              if (
                !pointBox ||
                pointBox.width < 1 ||
                pointBox.height < 1
              ) {
                continue;
              }

              await moveCinemaCursor(
                page,
                pointBox.x + pointBox.width / 2,
                pointBox.y + pointBox.height / 2,
                850
              );
            } catch {}
          }
        } else {
          // Fallback for canvas charts or charts without point elements.
          for (const position of [
            0.15,
            0.35,
            0.55,
            0.75,
            0.9,
          ]) {
            await moveCinemaCursor(
              page,
              updatedBox.x +
                updatedBox.width * position,
              updatedBox.y +
                updatedBox.height * 0.5,
              750
            );
          }
        }

        await safeWait(page, 700);
      } catch (error) {
        console.log(
          `Chart skipped (${selector}): ${error.message}`
        );
      }
    }
  }
}

// --------------------------------------------------
// TABLE DATA EXPLORATION
// --------------------------------------------------

async function hoverTableData(page) {
  console.log("Exploring table rows and columns...");

  const tables = page.locator("table");

  const tableCount = Math.min(
    await tables.count(),
    8
  );

  for (let t = 0; t < tableCount; t++) {
    const table = tables.nth(t);

    try {
      await table.scrollIntoViewIfNeeded();

      const rows = table.locator("tbody tr");

      const rowCount = Math.min(
        await rows.count(),
        SETTINGS.maxTableRows
      );

      for (let r = 0; r < rowCount; r++) {
        try {
          const row = rows.nth(r);

          if (!(await row.isVisible())) continue;

          const box = await row.boundingBox();

          if (!box || box.width < 50 || box.height < 5) {
            continue;
          }

          // Move across the row to highlight different columns.
          for (const position of [0.15, 0.5, 0.85]) {
            await moveCinemaCursor(
              page,
              box.x + box.width * position,
              box.y + box.height / 2,
              450
            );
          }
        } catch {}
      }
    } catch {}
  }
}

// --------------------------------------------------
// SECTION / KPI CARD EXPLORATION
// --------------------------------------------------

async function inspectPageContent(page) {
  console.log("Inspecting page sections...");

  const headings = page.locator(
    "h1, h2, h3, [role='heading']"
  );

  const headingCount = Math.min(
    await headings.count(),
    SETTINGS.maxHeadings
  );

  for (let i = 0; i < headingCount; i++) {
    await cameraFocus(headings.nth(i));
  }

  const cards = page.locator(
    "[class*='card'], [class*='stat'], [class*='metric'], [class*='panel']"
  );

  const cardCount = Math.min(
    await cards.count(),
    SETTINGS.maxCards
  );

  for (let i = 0; i < cardCount; i++) {
    const card = cards.nth(i);

    try {
      if (!(await card.isVisible())) continue;

      const box = await card.boundingBox();

      if (!box || box.width < 100 || box.height < 45) {
        continue;
      }

      await cameraFocus(card);
    } catch {}
  }
}

// --------------------------------------------------
// FULL CINEMATIC WALKTHROUGH FOR ONE PAGE
// --------------------------------------------------

async function cinematicWalkthrough(page, title) {
  console.log(`\nStarting cinematic tour: ${title}`);

  await settle(page);

  await setupCinemaCursor(page);

  // Start from the top of the page.
  await page.evaluate(() => {
    window.scrollTo({
      top: 0,
      behavior: "smooth",
    });
  });

  await safeWait(page, 1200);

  // Section titles and KPI cards.
  await inspectPageContent(page);

  // Zoom effects.
  for (const zoom of SETTINGS.zoomLevels) {
    await zoomShot(page, zoom);
  }

  await resetZoom(page);

  // Explore charts and individual data points.
  await hoverChartsAndData(page);

  // Explore transaction tables.
  await hoverTableData(page);

  // Horizontal movement across wide tables.
  await horizontalTour(page);

  // Slow full-page vertical movement.
  await verticalTour(page);

  // Final focus on the page heading.
  const firstHeading = page.locator(
    "h1, h2, [role='heading']"
  ).first();

  await cameraFocus(firstHeading);

  await safeWait(page, 1500);

  // Remove cursor overlay before moving to the next page.
  await page.evaluate(() => {
    document.querySelector("#cinema-cursor")?.remove();
  });

  await resetZoom(page);

  console.log(`Completed cinematic tour: ${title}`);
}

// --------------------------------------------------
// LOGIN
// --------------------------------------------------

async function login(page) {
  console.log("\nOpening application...");

  await page.goto(BASE_URL, {
    waitUntil: "domcontentloaded",
  });

  await settle(page);

  const passwordInput = page.locator(
    'input[type="password"]'
  ).first();

  // If login form is not visible, assume the session is active.
  if (!(await passwordInput.isVisible().catch(() => false))) {
    console.log("Existing session detected.");
    return;
  }

  if (!USERNAME || !PASSWORD) {
    throw new Error(
      "Set DEMO_USERNAME and DEMO_PASSWORD environment variables."
    );
  }

  const usernameInput = page.locator(
    'input[name="username"], input[name="email"], input[type="email"], input[type="text"]'
  ).first();

  await usernameInput.fill(USERNAME);
  await passwordInput.fill(PASSWORD);

  await safeWait(page, 700);

  // Login is the only application form action performed.
  const loginButton = page.getByRole("button", {
    name: /sign in|log in|login/i,
  }).first();

  await loginButton.click();

  await settle(page, 3000);

  console.log("Login completed.");
}

// --------------------------------------------------
// NAVIGATION
// --------------------------------------------------

async function navigateTo(page, pageName) {
  console.log(`\nNavigating to ${pageName}...`);

  const patterns = {
    "Daily Orders": /daily orders|orders/i,
    "Unpaid Bills": /unpaid bills/i,
    "Customers": /customers/i,
    "Billing": /billing/i,
    "Payments": /payments/i,
    "Reports": /reports/i,
    "Settings": /settings/i,
  };

  const pattern = patterns[pageName] ||
    new RegExp(pageName, "i");

  // Prefer sidebar links.
  let locator = page.getByRole("link", {
    name: pattern,
  }).first();

  if (!(await locator.isVisible().catch(() => false))) {
    // Some applications use buttons for sidebar navigation.
    locator = page.getByRole("button", {
      name: pattern,
    }).first();
  }

  if (!(await locator.isVisible().catch(() => false))) {
    console.log(
      `Navigation item not found: ${pageName}. Skipping.`
    );
    return false;
  }

  await locator.scrollIntoViewIfNeeded();

  // This click is only on the navigation item.
  await locator.click();

  await settle(page, 2200);

  return true;
}

// --------------------------------------------------
// MAIN RECORDING
// --------------------------------------------------

async function main() {
  await mkdir(OUTPUT_DIR, {
    recursive: true,
  });

  const browser = await chromium.launch({
    headless: false,
    slowMo: SETTINGS.slowMo,
    args: [
      "--disable-infobars",
      "--disable-features=Translate",
    ],
  });

  const context = await browser.newContext({
    viewport: {
      width: SETTINGS.width,
      height: SETTINGS.height,
    },

    deviceScaleFactor: 1,

    recordVideo: {
      dir: OUTPUT_DIR,
      size: {
        width: SETTINGS.width,
        height: SETTINGS.height,
      },
    },
  });

  const page = await context.newPage();

  logPageErrors(page);
// Debug failed network requests and 404 responses
page.on("response", (response) => {
  if (response.status() >= 400) {
    console.log(
      `[HTTP ${response.status()}] ${response.url()}`
    );
  }
});

page.on("requestfailed", (request) => {
  console.log(
    `[REQUEST FAILED] ${request.url()}`
  );

  console.log(
    `Reason: ${request.failure()?.errorText}`
  );
});
  let videoPath = null;

  try {
    // Login.
    await login(page);

    // Dashboard first.
    await page.goto(BASE_URL, {
      waitUntil: "domcontentloaded",
    });

    await settle(page, 3000);

    await cinematicWalkthrough(
      page,
      "Business Dashboard"
    );

    // All main application sections.
    for (const pageName of PAGES) {
      try {
        const navigated = await navigateTo(
          page,
          pageName
        );

        if (!navigated) continue;

        await cinematicWalkthrough(
          page,
          pageName
        );
      } catch (error) {
        console.error(
          `Could not complete ${pageName}:`,
          error.message
        );
      }
    }

    // Finish with the dashboard.
    console.log("\nReturning to dashboard...");

    await page.goto(BASE_URL, {
      waitUntil: "domcontentloaded",
    });

    await settle(page, 2500);

    await setupCinemaCursor(page);

    await moveCinemaCursor(
      page,
      SETTINGS.width / 2,
      180,
      1200
    );

    await safeWait(page, 2500);

    await page.evaluate(() => {
      document.querySelector("#cinema-cursor")?.remove();
    });

    console.log("\nCinematic walkthrough completed.");
  } catch (error) {
    console.error("\nRecording failed:", error);
  } finally {
    // Close context first so Playwright finalizes the video.
    const video = page.video();

    await context.close();

    if (video) {
      try {
        videoPath = await video.path();
      } catch {}
    }

    await browser.close();

    // Rename final recording.
    if (videoPath) {
      const timestamp = new Date()
        .toISOString()
        .replace(/[:.]/g, "-");

      const finalPath = path.join(
        OUTPUT_DIR,
        `tiffin-business-cinematic-${timestamp}.webm`
      );

      try {
        await rename(videoPath, finalPath);

        console.log("\n================================");
        console.log("VIDEO RECORDING SAVED");
        console.log(finalPath);
        console.log("================================");
      } catch (error) {
        console.error(
          "Video was recorded but could not be renamed:",
          error.message
        );

        console.log("Original video:", videoPath);
      }
    } else {
      console.log(
        "No video path was returned. Check the recording folder."
      );
    }

    try {
      const files = await readdir(OUTPUT_DIR);

      console.log("\nFiles in recording folder:");

      for (const file of files) {
        console.log(" -", file);
      }
    } catch {}
  }
}

main().catch((error) => {
  console.error("Fatal recording error:", error);
  process.exitCode = 1;
});
