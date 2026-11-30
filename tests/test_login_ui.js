// Renders the real frontend in jsdom and checks the demo sign-in buttons.
// Run:  npm i jsdom   (once, anywhere)   then   node tests/test_login_ui.js
const fs = require("fs");
const path = require("path");
const { JSDOM } = require("jsdom");

const root = path.join(__dirname, "..", "frontend");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8").replace(/<script[^>]*><\/script>/g, "");
const appJs = fs.readFileSync(path.join(root, "app.js"), "utf8");

const jwt = (claims) => ["h", Buffer.from(JSON.stringify(claims)).toString("base64url"), "s"].join(".");
let failures = 0;
const check = (ok, msg) => { console.log((ok ? "ok   " : "FAIL ") + msg); if (!ok) failures++; };

async function run(demoAccounts) {
  const dom = new JSDOM(html, { url: "http://site.example/", runScripts: "outside-only", pretendToBeVisual: true });
  const w = dom.window;
  w.CAMPUSFIND = { region: "ap-south-1", userPoolId: "p", clientId: "client123", apiUrl: "https://api.example/prod", demoAccounts };
  const calls = [];
  w.fetch = async (url, opts) => {
    const body = opts && opts.body ? JSON.parse(opts.body) : null;
    calls.push({ url, target: opts && opts.headers && opts.headers["X-Amz-Target"], body });
    if (String(url).startsWith("https://cognito-idp")) {
      if (body && body.AuthParameters && body.AuthParameters.PASSWORD === "wrong") {
        return { ok: false, status: 400, json: async () => ({ __type: "NotAuthorizedException", message: "Incorrect username or password." }) };
      }
      return { ok: true, status: 200, json: async () => ({ AuthenticationResult: { IdToken: jwt({ email: body.AuthParameters.USERNAME, exp: Date.now() / 1000 + 3600 }), RefreshToken: "r" } }) };
    }
    return { ok: true, status: 200, json: async () => ({ items: [], lost: 0, found: 0, resolved: 0 }) };
  };
  w.eval(appJs);
  await new Promise((r) => setTimeout(r, 30));   // let the initial #/login redirect re-render settle
  return { w, calls };
}

(async () => {
  // 1. buttons appear when demo accounts are configured
  const demo = [{ name: "Demo Alice", email: "success+alice@simulator.amazonses.com", password: "Demo@Campus2026" },
                { name: "Demo Bob", email: "success+bob@simulator.amazonses.com", password: "Demo@Campus2026" }];
  let { w, calls } = await run(demo);
  const btns = [...w.document.querySelectorAll(".demo-btn")];
  check(btns.length === 2, "two demo buttons rendered on the login page");
  check(/Sign in as Demo Alice/.test(btns[0].textContent) && /Sign in as Demo Bob/.test(btns[1].textContent), "buttons are labelled with the account names");
  check(!!w.document.querySelector(".tabs"), "normal sign in / sign up tabs still present");

  // 2. clicking signs in with that account and lands on the app
  btns[1].click();
  await new Promise((r) => setTimeout(r, 50));
  const auth = calls.find((c) => c.target === "AWSCognitoIdentityProviderService.InitiateAuth");
  check(!!auth && auth.body.AuthFlow === "USER_PASSWORD_AUTH" && auth.body.AuthParameters.USERNAME === demo[1].email
        && auth.body.AuthParameters.PASSWORD === demo[1].password && auth.body.ClientId === "client123",
        "clicking 'Demo Bob' sends InitiateAuth with Bob's credentials");
  check(!!w.localStorage.getItem("cf_auth"), "tokens stored after demo sign-in");
  check(w.location.hash === "#/", "navigated to the browse page");
  check(/Browse reports/.test(w.document.getElementById("view").textContent), "browse page rendered for the signed-in demo user");
  check(!w.document.querySelector(".demo-btn"), "login screen (and demo buttons) gone after sign-in");
  check(calls.some((c) => String(c.url).startsWith("https://api.example/prod/items")), "app loads items from the API with the demo token");

  // 3. failure shows an error and re-enables the button
  ({ w, calls } = await run([{ name: "Demo X", email: "x@y.z", password: "wrong" }]));
  const b = w.document.querySelector(".demo-btn");
  b.click();
  await new Promise((r) => setTimeout(r, 50));
  check(/Incorrect username or password/.test(w.document.querySelector(".err").textContent), "error message shown when demo sign-in fails");
  check(!b.disabled, "button re-enabled after a failure");

  // 4. no demo accounts -> no demo section
  ({ w } = await run([]));
  check(!w.document.querySelector(".demo"), "no demo section when demo accounts are disabled");
  ({ w } = await run(undefined));
  check(!w.document.querySelector(".demo"), "no demo section when config has no demoAccounts key");

  // 5. demo section is not shown on the sign-up tab
  ({ w } = await run(demo));
  [...w.document.querySelectorAll(".tabs button")].find((x) => /Sign up/.test(x.textContent)).click();
  check(!w.document.querySelector(".demo"), "demo buttons hidden on the sign-up tab");

  console.log(failures ? `\n${failures} check(s) failed` : "\nall UI checks passed");
  process.exit(failures ? 1 : 0);
})();
