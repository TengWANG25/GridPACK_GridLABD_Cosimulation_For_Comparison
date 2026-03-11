To run the simulation

```
docker run --rm -it \
  -v "$PWD":/work \
  -w /work \
  roi-img \
  /bin/bash -lc 'rm -rf build && cmake -S . -B build && cmake --build build -j4 && helics run --path=ieee8500_gpk_cosim_runner.json'

```


