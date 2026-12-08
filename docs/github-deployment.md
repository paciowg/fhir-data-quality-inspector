# Run the FHIR Data Quality Inspector on GitHub

The full Inspector runs in a private Codespace with a Python service, the Java HL7 validator, and workspace storage. GitHub Pages serves the browser-only simulation and its eight built-in scenarios. Both are for synthetic data.

## Full Inspector in Codespaces

1. Open the [GitHub repository](https://github.com/paciowg/fhir-data-quality-inspector), select the branch to test, and choose **Code > Codespaces > Create codespace**. The dev container requests four cores, installs Java 25 alongside Python 3.12 and curl, and runs `./scripts/setup.sh`.
2. After setup completes, run these commands in the Codespace terminal:

   ```bash
   .venv/bin/python -m unittest discover -s tests -v
   .venv/bin/python scripts/prepare_baseline.py &&
   ./scripts/start.sh &&
   curl -fsS http://127.0.0.1:8766/api/v1/health
   ```

   If upstream package bytes have moved, restore the matching `baseline/` and `validator/` directories under `.runtime/` from the approved archive. If the archive is unavailable, follow the [baseline update procedure](design/implementation-status.md) and review the lock change before using the new snapshot. Start the service after baseline preparation succeeds.
3. In a terminal on your computer, sign in with [GitHub CLI](https://cli.github.com/) and run `gh codespace ports forward 8766:8766`. If GitHub CLI reports a missing `codespace` scope, run `gh auth refresh -h github.com -s codespace` with your signed-in account, then retry. Select the Codespace and leave the tunnel running. Keep the port private and use the same port on both ends so the application's loopback Host and Origin checks continue to work. Open [the live Inspector](http://127.0.0.1:8766/live/) in your local browser.
4. In **Synthetic demonstration tools**, select **invalid code** and choose **Inspect locally**. Wait for the run to finish. Confirm that the captured Java output shows the validator ran and that the report JSON and evidence ZIP download and open. A completed validation can report deliberate fixture defects. The live inspection stores its evidence in `.runtime/`.
5. Run `./scripts/stop.sh --timeout 900` in the Codespace and stop it after the service drains. Download any synthetic evidence you intend to retain before deleting the Codespace.

## Simulated demo on GitHub Pages

1. Confirm the approved site audience with the repository administrator. A private source repository can have a public Pages site. [GitHub Pages visibility](https://docs.github.com/en/enterprise-cloud%40latest/pages/getting-started-with-github-pages/changing-the-visibility-of-your-github-pages-site)
2. Once the workflow is on `main`, use **Settings > Pages > Build and deployment > Source > GitHub Actions**. Set the approved site visibility before the first successful deployment. Open **Actions > Simulated Inspector demo > Run workflow** and select `main`. Subsequent pushes to `main` deploy automatically. Pull requests run the prototype tests without publishing. If the merge triggered a deployment before Pages was enabled, use the manual run to deploy it after setup.
3. Open the URL shown in the workflow deployment. Run all eight scenarios, replay a report, and export JSON. The deployed demo uses only the five static prototype files and makes no live inspection API requests.
