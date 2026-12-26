# puts out/ on its own branch, one commit, nothing else in it
set -e
D=$(mktemp -d); cp -r out/. $D/
(cd $D && find . -name '*.png' | xargs -P4 -I{} sh -c 'python3 -c "
import sys
from PIL import Image
f=sys.argv[1]; im=Image.open(f).convert(\"RGB\"); im=im.crop((0,0,im.width,min(im.height,4200))); im.save(f[:-3]+\"jpg\",quality=62)" {} && rm {}')
cd $D && git init -q && git checkout -qb out && git add -A && git -c user.name=scratch -c user.email=scratch@users.noreply.github.com commit -qm "Scratch output" 
git push -qf "https://x-access-token:$GH_TOKEN@github.com/$GITHUB_REPOSITORY" out:claude/scratch-041-out-$1
