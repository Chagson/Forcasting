import express from 'express';
import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const root = path.resolve(__dirname, '..');

const app = express();
app.use(express.json());

function runPython(args) {
  return new Promise((resolve, reject) => {
    const child = spawn('python3', args, { cwd: root });
    let stdout = '';
    let stderr = '';

    child.stdout.on('data', (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
    });
    child.on('close', (code) => {
      if (code !== 0) {
        reject(new Error(stderr || `Python exited with code ${code}`));
        return;
      }
      try {
        resolve(JSON.parse(stdout));
      } catch (error) {
        reject(new Error(`Invalid Python JSON: ${error.message}\n${stdout}`));
      }
    });
  });
}

app.get('/api/products', async (_req, res) => {
  try {
    const result = await runPython(['scripts/forecast_model.py', '--list-products']);
    res.json(result);
  } catch (error) {
    res.status(500).json({ error: error.message });
  }
});

app.post('/api/forecast', async (req, res) => {
  try {
    const params = req.body ?? {};
    const args = [
      'scripts/forecast_model.py',
      '--mode',
      String(params.mode ?? 'total'),
      '--product',
      String(params.product ?? 'SKU-1001'),
      '--days',
      String(params.days ?? 60),
      '--event-day',
      String(params.eventDay ?? 14),
      '--event-uplift',
      String(params.eventUplift ?? 18),
      '--pull-forward',
      String(params.pullForward ?? 0.12),
      '--model',
      String(params.model ?? 'ensemble'),
      '--tolerance-pct',
      String(params.tolerancePct ?? 5),
      '--evaluation',
      String(params.evaluation ?? 'rolling')
    ];
    const result = await runPython(args);
    res.json(result);
  } catch (error) {
    res.status(500).json({ error: error.message });
  }
});

app.post('/api/model-comparison', async (req, res) => {
  try {
    const params = req.body ?? {};
    const args = [
      'scripts/forecast_model.py',
      '--compare-models',
      '--mode',
      String(params.mode ?? 'total'),
      '--product',
      String(params.product ?? 'SKU-1001'),
      '--tolerance-pct',
      String(params.tolerancePct ?? 5),
      '--evaluation',
      String(params.evaluation ?? 'rolling')
    ];
    const result = await runPython(args);
    res.json(result);
  } catch (error) {
    res.status(500).json({ error: error.message });
  }
});

app.use('/data', express.static(path.join(root, 'data')));

const port = Number(process.env.API_PORT || 3001);

app.listen(port, () => {
  console.log(`Forecast API running on http://localhost:${port}`);
});
