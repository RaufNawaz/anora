// Chromium flags for the real GPU: ANGLE on Metal (macOS) or Direct3D 11 (Windows); elsewhere Chromium's default backend.
const angle = { darwin: "metal", win32: "d3d11" }[process.platform];
module.exports = [...(angle ? [`--use-angle=${angle}`] : []), "--enable-gpu", "--ignore-gpu-blocklist"];
