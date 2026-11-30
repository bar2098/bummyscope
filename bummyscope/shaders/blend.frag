// One mixer step: put an RGBA layer over the running mix with its blend mode.
uniform sampler2D u_base, u_top;
uniform int   u_mode;
uniform float u_amount;
void main() {
    vec3 base = texture(u_base, uv).rgb;
    vec4 top = texture(u_top, uv);
    fragColor = vec4(blend(base, top.rgb, u_mode, top.a * u_amount), 1.0);
}
