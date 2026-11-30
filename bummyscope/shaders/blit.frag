// Draws the finished frame into a window, letterboxed.
uniform sampler2D u_tex;
uniform vec2 u_scale;
void main() {
    vec2 st = (uv - 0.5) / u_scale + 0.5;
    if (any(lessThan(st, vec2(0.0))) || any(greaterThan(st, vec2(1.0)))) fragColor = vec4(0, 0, 0, 1);
    else fragColor = vec4(texture(u_tex, st).rgb, 1.0);
}
