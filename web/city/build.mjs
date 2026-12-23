import {readFileSync, writeFileSync} from 'node:fs';
import {build} from 'esbuild';
import {deflateSync} from 'node:zlib';
import {shoreline} from './scenery.js';

// The shore distance field depends only on the landscape, never vault data.
const shore=deflateSync(shoreline()).toString('base64');
const read = file => readFileSync(file,'utf8').replace(/^\uFEFF/, '');
const fonts = [400,600,800].map(weight => {
  const data = readFileSync('node_modules/@fontsource/overpass/files/overpass-latin-'+weight+'-normal.woff2');
  return '@font-face{font-family:Overpass;font-weight:'+weight+';font-display:swap;src:url(data:font/woff2;base64,'+data.toString('base64')+') format("woff2")}';
});
const worker = await build({entryPoints:['worker.js'],bundle:true,format:'iife',
  minify:true,target:'es2022',write:false,legalComments:'inline'});
const js = await build({entryPoints:['start.js'], bundle:true, format:'esm',
  define:{__SHORE__:JSON.stringify(shore),__CITY_WORKER__:JSON.stringify(deflateSync(worker.outputFiles[0].contents).toString('base64'))},
  minify:true, target:'es2022', write:false, legalComments:'inline'});
const license = ['three','@fontsource/overpass'].map(name=>read('node_modules/'+name+'/LICENSE')).join('\n');
const page = read('index.html').replace('<!-- styles -->',()=>'<style>'+fonts.join('')+read('style.css')+'</style>')
  .replace('<!-- scripts -->',()=>'<script type="module">/*\n'+license+'\n*/\n'+js.outputFiles[0].text+'</script>');
writeFileSync('../../src/brain/interfaces/vault_city.html',page.replace(/[ \t]+$/gm,'').replace(/^ +\t/gm,'\t'));
