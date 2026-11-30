// ARABESQUE: recursive graphics from a basic shape repeated `depth` times.
// Each recursion level k grows by Increment, rotates by Rotation Inc and
// wobbles its radius by Radius Inc; three color oscillators (A,B,C -> R,G,B)
// color the levels either over time (Cycle) or across depth (Deep).
// Output: RGBA (alpha = coverage) consumed by layer.frag.

uniform int   u_form, u_order, u_depth, u_line, u_draw, u_colmode, u_fx, u_fy, u_fcomb;
uniform float u_inc, u_rot, u_rot_inc, u_rad_amt, u_rad, u_rad_inc, u_zoom, u_width;
uniform vec3  u_cvol, u_cfreq, u_cbase, u_cphase, u_ccycle;
uniform ivec3 u_cwave;

float sd_polygon(vec2 p, float r, int n) {
    float an = PI / float(n);
    float a = atan(p.y, p.x);
    float bn = mod(a + an, 2.0 * an) - an;
    return length(p) * cos(bn) - r * cos(an);
}

float sd_segment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
    return length(pa - ba * h);
}

float sd_box(vec2 p, vec2 b) {
    vec2 d = abs(p) - b;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

float fcoord(float v, int mode) { return mode == 0 ? v : sign(v) * sqrt(abs(v)); }

// Signed distance of recursion level k (negative inside).
float shape_sd(vec2 p, int k, float rad, out bool line_only) {
    line_only = false;
    float n = float(u_order);
    float fk = float(k);
    if (u_form == 0) return length(p) - rad;                         // Circles
    if (u_form == 1) return sd_polygon(p, rad, max(u_order, 3));     // Polygons
    if (u_form == 2 || u_form == 3) {                                // Spinlines / Spincircles
        float sector = TAU / n;
        float a = atan(p.y, p.x);
        float j = floor(a / sector + 0.5);
        vec2 dir = vec2(cos(j * sector), sin(j * sector));
        if (u_form == 2) { line_only = true; return sd_segment(p, vec2(0.0), dir * rad); }
        return length(p - dir * rad) - rad * 0.25;
    }
    if (u_form == 4 || u_form == 5) {                                // Y Grid / X Grid
        line_only = true;
        float c = u_form == 4 ? p.y : p.x;
        // evenly spaced lines around the center, each wobbling by its radius modulation
        float pos = (fk - (float(u_depth) - 1.0) * 0.5) * u_inc * 2.0 + (rad - 0.05 - fk * u_inc);
        return abs(c - pos);
    }
    if (u_form == 6) {                                               // Tunnel
        float z = fract(fk / float(u_depth) + u_rad * 0.25);
        float s = 0.04 / max(1.0 - z, 0.02);
        line_only = true;
        return abs(sd_box(p, vec2(s * 1.33, s)));
    }
    // Function: contour family of f(x), f(y), f(x,y) or f(y,x)
    line_only = true;
    float X = fcoord(p.x, u_fx) * n;
    float Y = fcoord(p.y, u_fy) * n;
    float level = (fk / max(float(u_depth) - 1.0, 1.0) * 2.0 - 1.0) * (0.5 + u_rad_amt);
    float wob = rad;
    float v;
    if (u_fcomb == 0) v = p.y - wob * sin(X + fk * u_rot_inc * TAU) - level * 0.2;
    else if (u_fcomb == 1) v = p.x - wob * sin(Y + fk * u_rot_inc * TAU) - level * 0.2;
    else if (u_fcomb == 2) v = (sin(X) * sin(Y) - level) * 0.15;
    else v = (sin(Y + sin(X + fk * u_rot_inc * TAU)) - level) * 0.15;
    return abs(v);
}

vec3 level_color(int k) {
    float fk = float(k);
    float d = fk / max(float(u_depth), 1.0);
    // Cycle: colors run over time (u_ccycle is integrated freq) with a small per-level step.
    // Deep: colors run across the recursion depth, drifting slowly in time.
    vec3 ph = u_colmode == 0 ? u_ccycle + fk * 0.03 * u_cfreq : d * u_cfreq + u_ccycle * 0.1;
    vec3 c;
    c.r = u_cbase.r + u_cvol.r * 0.5 * wave(u_cwave.r, ph.r + u_cphase.r);
    c.g = u_cbase.g + u_cvol.g * 0.5 * wave(u_cwave.g, ph.g + u_cphase.g);
    c.b = u_cbase.b + u_cvol.b * 0.5 * wave(u_cwave.b, ph.b + u_cphase.b);
    return clamp(c, 0.0, 1.0);
}

void main() {
    float aspect = u_res.x / u_res.y;
    vec2 p = (uv - 0.5) * vec2(aspect, 1.0) * 2.0 / u_zoom;
    float px = 2.0 / u_res.y / u_zoom;                 // one pixel in shape space
    float w = mix(px, 0.08, u_width * u_width) + px;   // line half-width
    vec3 col = vec3(0.0);
    float alpha = 0.0;
    // Far (big) levels first so smaller ones draw on top in Normal mode.
    for (int i = 63; i >= 0; i--) {
        if (i >= u_depth) continue;
        float fk = float(i);
        float rad = 0.05 + fk * u_inc + u_rad_amt * 0.3 * sin(TAU * (u_rad + fk * u_rad_inc));
        // Grids stay parallel: the whole grid turns, levels do not fan out.
        float ang = TAU * (u_rot + ((u_form == 4 || u_form == 5) ? 0.0 : fk * u_rot_inc));
        vec2 q = rot2(p, -ang);
        bool line_only;
        float d = shape_sd(q, i, rad, line_only);
        float cov = (u_line == 0 || line_only)
            ? 1.0 - smoothstep(w - px, w + px, abs(d))
            : 1.0 - smoothstep(-px, px, d);
        if (cov <= 0.0) continue;
        vec3 lc = level_color(i);
        if (u_draw == 0) col = mix(col, lc, cov);
        else col += lc * cov * 0.5;
        alpha = max(alpha, cov);
    }
    fragColor = vec4(clamp(col, 0.0, 1.0), alpha);
}
