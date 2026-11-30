// Shared helpers, prepended to every fragment shader.
// GLSL 330 core: runs on macOS (GL 4.1 core), Linux Mesa (Intel/AMD) and NVIDIA.

#define PI 3.14159265359
#define TAU 6.28318530718

in vec2 uv;            // 0..1, origin bottom-left
out vec4 fragColor;

uniform float u_time;
uniform vec2 u_res;     // render target size in pixels
uniform sampler2D u_lut; // attractor lookup: r = Lorenz, g = Rössler (4096 x 1)

float hash11(float n) { return fract(sin(n * 12.9898) * 43758.5453); }
float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float value_noise(float p) {
    float i = floor(p);
    float f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(hash11(i), hash11(i + 1.0), f) * 2.0 - 1.0;
}

// The eight oscillator shapes. p is phase in cycles. Output -1..1.
float wave(int kind, float p) {
    float fr = fract(p);
    if (kind == 0) return sin(TAU * p);                       // SINE
    if (kind == 1) return fr < 0.5 ? 1.0 : -1.0;               // SQUARE
    if (kind == 2) return 2.0 * fr - 1.0;                      // RAMP up
    if (kind == 3) return 1.0 - 2.0 * fr;                      // RAMP down
    if (kind == 4) return 1.0 - 4.0 * abs(fr - 0.5);           // TRIANGLE
    if (kind == 5) return value_noise(p * 4.0);                // NOISE
    vec2 a = texture(u_lut, vec2(fr, 0.5)).rg;                 // chaotic attractors
    return kind == 6 ? a.r : a.g;                              // LORENZ / RÖSSLER
}

vec3 hsv2rgb(vec3 c) {
    vec3 k = mod(vec3(5.0, 3.0, 1.0) + c.x * 6.0, 6.0);
    return c.z - c.z * c.y * clamp(min(k, 4.0 - k), 0.0, 1.0);
}

vec3 rgb2hsv(vec3 c) {
    vec4 K = vec4(0.0, -1.0 / 3.0, 2.0 / 3.0, -1.0);
    vec4 p = mix(vec4(c.bg, K.wz), vec4(c.gb, K.xy), step(c.b, c.g));
    vec4 q = mix(vec4(p.xyw, c.r), vec4(c.r, p.yzx), step(p.x, c.r));
    float d = q.x - min(q.w, q.y);
    float e = 1.0e-10;
    return vec3(abs(q.z + (q.w - q.y) / (6.0 * d + e)), d / (q.x + e), q.x);
}

vec3 hue_shift(vec3 c, float h) {
    vec3 hsv = rgb2hsv(c);
    hsv.x = fract(hsv.x + h);
    return hsv2rgb(hsv);
}

// Blend `top` over `base` using mode m, mixed in by amount a (0..1).
vec3 blend(vec3 base, vec3 top, int m, float a) {
    vec3 r;
    if (m == 0) r = top;                                   // Replace
    else if (m == 1) r = base + top;                       // Add
    else if (m == 2) r = base + (1.0 - top);               // Add Inv
    else if (m == 3) r = abs(base - top);                  // Add Diff (difference)
    else if (m == 4) r = base * top;                       // Multiply
    else if (m == 5) r = base - (1.0 - top);               // Sub Inv
    else if (m == 6) r = base - top;                       // Sub Diff
    else if (m == 7) r = 1.0 - (1.0 - base) * (1.0 - top); // Screen
    else if (m == 8) r = max(base, top);                   // Lighten
    else if (m == 9) r = min(base, top);                   // Darken
    else r = mix(2.0 * base * top, 1.0 - 2.0 * (1.0 - base) * (1.0 - top), step(0.5, base)); // Overlay
    return mix(base, clamp(r, 0.0, 1.0), clamp(a, 0.0, 1.0));
}

vec2 rot2(vec2 p, float a) {
    float c = cos(a), s = sin(a);
    return vec2(c * p.x - s * p.y, s * p.x + c * p.y);
}
