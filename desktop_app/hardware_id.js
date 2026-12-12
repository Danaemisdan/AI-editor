const { execSync } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');

/**
 * Generates a persistent cryptographic hardware fingerprint from machine UUID,
 * primary network MAC, CPU model, and OS platform so licenses bind strictly to one laptop.
 */
function getHardwareFingerprint() {
  let machineId = '';
  try {
    if (process.platform === 'darwin') {
      machineId = execSync("ioreg -rd1 -c IOPlatformExpertDevice | awk -F'\"' '/IOPlatformUUID/{print $4}'", { encoding: 'utf8' }).trim();
    } else if (process.platform === 'win32') {
      machineId = execSync('reg query HKLM\\SOFTWARE\\Microsoft\\Cryptography /v MachineGuid', { encoding: 'utf8' })
        .split('REG_SZ').pop().trim();
    } else if (fs.existsSync('/etc/machine-id')) {
      machineId = fs.readFileSync('/etc/machine-id', 'utf8').trim();
    }
  } catch (_) {}

  const ifaces = os.networkInterfaces();
  let mac = '';
  for (const name of Object.keys(ifaces)) {
    for (const item of ifaces[name] || []) {
      if (!item.internal && item.mac && item.mac !== '00:00:00:00:00:00') {
        mac = item.mac;
        break;
      }
    }
    if (mac) break;
  }

  const raw = [
    machineId || os.hostname(),
    process.platform,
    os.arch(),
    mac,
    (os.cpus()[0] || {}).model || 'cpu',
  ].join('|');

  return {
    fingerprint: crypto.createHash('sha256').update(raw).digest('hex'),
    hostname: os.hostname(),
    os_platform: `${os.platform()} ${os.release()}`,
    cpu_arch: os.arch(),
  };
}

module.exports = { getHardwareFingerprint };
