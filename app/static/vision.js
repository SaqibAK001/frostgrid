/* Lightweight, untrained image-quality/visibility proxy. No metres or probability claims. */
(function(root){
function assessVisibility(rgba,w,h){
 if(w<32||h<32||rgba.length!==w*h*4)throw Error('Image too small');
 const gray=new Float32Array(w*h);let sum=0,sq=0,clipped=0;
 for(let i=0;i<gray.length;i++){const v=.2126*rgba[4*i]+.7152*rgba[4*i+1]+.0722*rgba[4*i+2];gray[i]=v;sum+=v;sq+=v*v;if(v<12||v>245)clipped++;}
 const mean=sum/gray.length,contrast=Math.sqrt(Math.max(0,sq/gray.length-mean*mean));let edge=0,n=0;
 for(let y=Math.floor(h*.25);y<h-1;y++)for(let x=1;x<w-1;x++){const i=y*w+x;edge+=Math.hypot(gray[i+1]-gray[i-1],gray[i+w]-gray[i-w])/2;n++;}
 edge/=n;const quality=mean<35||mean>230||clipped/gray.length>.6?'inconclusive':'usable';
 const haze=Math.round(100*Math.max(0,Math.min(1,1-(contrast/65*.65+edge/35*.35))));
 return {quality,contrast:+contrast.toFixed(1),edge:+edge.toFixed(1),haze:quality==='usable'?haze:null,label:quality==='inconclusive'?'Lighting unsuitable':haze>=70?'Low contrast / possible haze':haze>=40?'Moderate contrast':'Higher contrast'};
}
root.assessVisibility=assessVisibility;if(typeof module!=='undefined')module.exports={assessVisibility};
})(typeof window!=='undefined'?window:globalThis);

