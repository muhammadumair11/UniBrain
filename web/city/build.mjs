import {readFileSync, writeFileSync} from 'node:fs';
import {build} from 'esbuild';
const read = file => readFileSync(file,'utf8').replace(/^\uFEFF/, '');
const fonts = [400,600,800].map(weight => {
  const data = readFileSync('node_modules/@fontsource/overpass/files/overpass-latin-'+weight+'-normal.woff2');
  return '@font-face{font-family:Overpass;font-weight:'+weight+';font-display:swap;src:url(data:font/woff2;base64,'+data.toString('base64')+') format("woff2")}';
});
const js = await build({entryPoints:['start.js'], bundle:true, format:'esm',
  minify:true, target:'es2022', write:false, legalComments:'inline'});
const license = ['three','@fontsource/overpass'].map(name=>read('node_modules/'+name+'/LICENSE')).join('\n');
const page = read('index.html').replace('<!-- styles -->',()=>'<style>'+fonts.join('')+read('style.css')+'</style>')
  .replace('<!-- scripts -->',()=>'<script type="module">/*\n'+license+'\n*/\n'+js.outputFiles[0].text+'</script>');
writeFileSync('../../src/brain/interfaces/vault_city.html',page);
