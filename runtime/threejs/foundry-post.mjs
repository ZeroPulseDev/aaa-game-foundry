/* A bounded WebGL post pass. Bloom is a screen-space highlight halo. */
import {T,capabilities} from './foundry-graphics.mjs';

const fragment=`
uniform sampler2D sourceColor;
uniform sampler2D sourceDepth;
uniform vec2 pixel;
uniform vec3 fogColor;
uniform float bloom;
uniform float saturation;
uniform float depthFog;
uniform float nearPlane;
uniform float farPlane;
uniform bool sortEdges;
varying vec2 texcoord;
float value(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
vec3 bright(vec3 c){return c*max(0.0,1.0-1.0/max(1.0,value(c)));}
void main(){
  vec3 c=texture2D(sourceColor,texcoord).rgb;
  if(sortEdges){
    vec3 a=texture2D(sourceColor,texcoord+vec2(0.,-pixel.y)).rgb;
    vec3 b=texture2D(sourceColor,texcoord+vec2(0.,pixel.y)).rgb;
    vec3 l=texture2D(sourceColor,texcoord+vec2(-pixel.x,0.)).rgb;
    vec3 r=texture2D(sourceColor,texcoord+vec2(pixel.x,0.)).rgb;
    float v=value(c), lo=min(v,min(min(value(a),value(b)),min(value(l),value(r))));
    float hi=max(v,max(max(value(a),value(b)),max(value(l),value(r))));
    if(hi-lo>.042){
      vec2 edge=abs(value(a)+value(b)-2.*v)>abs(value(l)+value(r)-2.*v)?vec2(pixel.x,0.):vec2(0.,pixel.y);
      c=mix(c,(texture2D(sourceColor,texcoord-edge*.65).rgb+texture2D(sourceColor,texcoord+edge*.65).rgb)*.5,.66);
    }
  }
  if(bloom>0.){
    vec3 halo=vec3(0.);
    for(int j=0;j<4;j++){
      vec2 delta=vec2(cos(float(j)*1.5708),sin(float(j)*1.5708))*pixel*3.0;
      halo+=bright(texture2D(sourceColor,texcoord+delta).rgb);
    }
    c+=halo*bloom*.25;
  }
  if(depthFog>0.){
    float z=texture2D(sourceDepth,texcoord).r;
    float dist=nearPlane*farPlane/(farPlane-z*(farPlane-nearPlane));
    c=mix(c,fogColor,depthFog*smoothstep(farPlane*.12,farPlane*.7,dist));
  }
  c=mix(vec3(value(c)),c,saturation);
  gl_FragColor=vec4(max(vec3(0.),c),1.);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

export function createPost(renderer,resources,owner,settings,budget) {
  const caps=capabilities(renderer), notes=[];
  const allowed=Math.max(0,budget.post_effects);
  const requested=[settings.aa==='fxaa',settings.bloom>0,settings.grading!==1,settings.depth_fog>0];
  let effects=0;
  const [fxaa,bloom,grading,fog]=requested.map(enabled=>enabled && effects++<allowed);
  if (requested.filter(Boolean).length>allowed) notes.push('Some effects were omitted by the quality budget');
  if (bloom && !caps.float_color_buffer) notes.push('Bloom requires a float color buffer and was disabled');
  const samples=settings.aa==='msaa'?Math.min(4,caps.max_samples):0;
  if (settings.aa==='msaa' && !samples) notes.push('Multisampling is unavailable');
  if (!(fxaa || bloom && caps.float_color_buffer || grading || fog || samples) || budget.render_targets<1) {
    if (budget.render_targets<1 && requested.some(Boolean)) notes.push('Post target omitted by the render-target budget');
    return {render:(scene,camera)=>renderer.render(scene,camera),resize(){},notes,targets:0};
  }
  const target=resources.keep(owner,new T.WebGLRenderTarget(1,1,{type:caps.float_color_buffer?T.HalfFloatType:T.UnsignedByteType,
    samples,depthTexture:new T.DepthTexture(1,1,T.UnsignedIntType)}),'render-target');
  const uniforms={sourceColor:{value:target.texture},sourceDepth:{value:target.depthTexture},pixel:{value:new T.Vector2()},
    fogColor:{value:new T.Color()},bloom:{value:bloom&&caps.float_color_buffer?settings.bloom:0},saturation:{value:grading?settings.grading:1},
    depthFog:{value:fog?settings.depth_fog:0},nearPlane:{value:.1},farPlane:{value:100},sortEdges:{value:fxaa}};
  const quad=new T.Scene(), camera2=new T.Camera();
  const material=resources.keep(owner,new T.ShaderMaterial({uniforms,depthTest:false,depthWrite:false,
    vertexShader:'varying vec2 texcoord; void main(){texcoord=uv; gl_Position=vec4(position.xy,0.,1.);}',fragmentShader:fragment}),'post-material');
  const mesh=new T.Mesh(resources.keep(owner,new T.PlaneGeometry(2,2),'post-geometry'),material);
  mesh.frustumCulled=false; quad.add(mesh);
  return {notes,targets:1,resize(w,h) { target.setSize(w,h); uniforms.pixel.value.set(1/w,1/h); },render(scene,camera) {
    uniforms.nearPlane.value=camera.near; uniforms.farPlane.value=camera.far;
    uniforms.fogColor.value.copy(scene.fog?.color??new T.Color());
    const previous=renderer.getRenderTarget();
    renderer.setRenderTarget(target);
    try { renderer.render(scene,camera); } finally { renderer.setRenderTarget(previous); }
    renderer.render(quad,camera2);
  }};
}
