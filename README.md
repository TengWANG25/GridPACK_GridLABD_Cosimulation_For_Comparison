# Docker Image with Project Toolsets

The various software tools required for this project are included in a docker image built by the [Dockerfile](docker/Dockerfile) given in roi-uncc/docker. This image is built by executing:

```bash
docker build -t roi-img .
```
in the directory Dockerfile exists in.

The image can be run using :

```bash
docker run --rm -v /ABSOLUTE/PATH/ON/HOST:/ABSOLUTE/PATH/ON/CONTAINER -i -t roi-img /bin/bash
```
This binds a local host directory to a directory in the container and is a good way to persist files between different invocations of this image.

The included open source softwares are: HELICS, GridLab-D and GridPACK.


To run the simulation

```
docker run --rm -it \
  -v "$PWD":/work \
  -w /work \
  roi-img \
  /bin/bash -lc 'rm -rf build && cmake -S . -B build && cmake --build build -j4 && helics run --path=ieee8500_gpk_cosim_runner.json'

```


