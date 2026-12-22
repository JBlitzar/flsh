"""Fused Metal kernel for the hit search: one GPU thread per ray, marching in registers.

Same algorithm and float32 math as optics.find_hit (march, bisect, one secant step), which stays as the reference
and the fallback for CPU/CUDA and for walls without a Bernstein coefficient table.
"""
import torch

MAX_COEFFICIENTS = 16

SOURCE = """
#include <metal_stdlib>
using namespace metal;

inline float bern(constant float* c, int count, float u) {
    float p[%d];
    for (int i = 0; i < count; ++i) p[i] = c[i];
    for (int k = count - 1; k > 0; --k)
        for (int i = 0; i < k; ++i) p[i] = p[i] + (p[i + 1] - p[i]) * u;
    return p[0];
}

inline float gap(float ox, float oy, float oz, float tx, float ty, float z, constant float* table, int count, float depth) {
    float x = ox + tx * (z - oz), y = oy + ty * (z - oz);
    float rho2 = max(x * x + y * y, 1e-12f);
    float c2 = (x * x - y * y) / rho2;
    float c4 = 2 * c2 * c2 - 1, c8 = 2 * c4 * c4 - 1;
    float u = z / depth;
    float radius = bern(table, count, u) + bern(table + count, count, u) * c4 + bern(table + 2 * count, count, u) * c8;
    return sqrt(x * x + y * y) - radius;
}

kernel void find_hit(device const float* ox [[buffer(0)]], device const float* oy [[buffer(1)]],
                     device const float* oz [[buffer(2)]], device const float* tx [[buffer(3)]],
                     device const float* ty [[buffer(4)]], constant float* table [[buffer(5)]],
                     device float* z_out [[buffer(6)]], device float* hit_out [[buffer(7)]],
                     constant float& depth [[buffer(8)]], constant int& count [[buffer(9)]],
                     constant int& samples [[buffer(10)]], constant int& refine [[buffer(11)]],
                     uint i [[thread_position_in_grid]]) {
    float x0 = ox[i], y0 = oy[i], z0 = oz[i], sx = tx[i], sy = ty[i];
    float span = max(depth - z0, 0.0f);
    float low = z0, high = z0;
    bool hit = false;
    for (int k = 1; k <= samples; ++k) {
        float z = z0 + span * (float(k) / float(samples));
        if (gap(x0, y0, z0, sx, sy, z, table, count, depth) > 0) { high = z; hit = true; break; }
        low = z;
    }
    if (!hit) { high = z0 + span; low = z0 + span * (float(samples - 1) / float(samples)); }
    for (int k = 0; k < refine; ++k) {
        float middle = (low + high) / 2;
        if (gap(x0, y0, z0, sx, sy, middle, table, count, depth) > 0) high = middle; else low = middle;
    }
    float gap_low = gap(x0, y0, z0, sx, sy, low, table, count, depth);
    float gap_high = gap(x0, y0, z0, sx, sy, high, table, count, depth);
    float result = high;
    if (gap_low <= 0 && gap_high > 0) result = low + (high - low) * (-gap_low / max(gap_high - gap_low, 1e-12f));
    z_out[i] = result;
    hit_out[i] = hit ? 1.0f : 0.0f;
}
""" % MAX_COEFFICIENTS

_library = None


def available(wall, device):
    return device.type == "mps" and hasattr(wall, "coefficient_table") and hasattr(torch.mps, "compile_shader")


@torch.no_grad()
def find_hit(wall, ox, oy, oz, tx, ty, samples=64, refine=8):
    global _library
    if _library is None:
        _library = torch.mps.compile_shader(SOURCE)
    table = getattr(wall, "_coefficient_table", None)
    if table is None:
        table = wall.coefficient_table().detach().float().contiguous()
        wall._coefficient_table = table
    count = table.shape[1]
    if count > MAX_COEFFICIENTS:
        raise ValueError(f"polynomial degree needs {count} coefficients; raise MAX_COEFFICIENTS")
    z_out, hit_out = torch.empty_like(ox), torch.empty_like(ox)
    depth = float(wall.depth.detach()) if torch.is_tensor(wall.depth) else wall.depth
    _library.find_hit(ox.contiguous(), oy.contiguous(), oz.contiguous(), tx.contiguous(), ty.contiguous(), table.flatten(),
                      z_out, hit_out, depth, count, samples, refine, threads=len(ox))
    return z_out, hit_out > 0.5
