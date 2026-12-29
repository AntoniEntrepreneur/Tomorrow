# Construction page browser tests

Install the JavaScript test dependency and Chromium once, then run the browser suite:

```sh
npm install
npx playwright install chromium
npm run test:browser
```

The suite has two kinds of test:

- **Stubbed.** Most files (`helpers.cjs`'s `setupBrowserTest`) serve the production page and
  JavaScript modules from a static file server, then stub the HTTP endpoints with `page.route`
  so the test can assert the requests a visible action makes, or exercise a case the real
  server cannot easily produce (the server down, a server error, a slow response).
- **Real server.** `real_server.cjs`'s `setupRealServerBrowserTest` starts the actual Session
  server (`tomorrow.session_http`) as a subprocess, on a free port, with a temporary data folder
  and a temporary output (Desktop) folder, a fixed clock, and made-up data. Nothing is stubbed:
  Calendar and Reminders import nothing because EventKit only exists on macOS, and weather never
  calls out because no weather location is ever saved in the temporary data folder. Both temp
  folders are deleted when the test's `after` hook stops the server, so a run leaves nothing
  behind. Use this seam for anything that must be checked against what the server actually wrote
  or decided — for example `real_submit.test.cjs`, which performs a real Submit through the UI
  and reads the written Plan HTML back off disk.
