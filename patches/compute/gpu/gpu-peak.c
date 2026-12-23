/* Peak speed of the Adreno 630 through OpenCL (rusticl): fp32, fp16, memory copy and the cost of one small job.
 * build: gcc -O2 gpu-peak.c -l:libOpenCL.so.1 -o gpu-peak    run: RUSTICL_ENABLE=msm ./gpu-peak */
#define CL_TARGET_OPENCL_VERSION 120
#include <CL/cl.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static const char *src =
"#pragma OPENCL EXTENSION cl_khr_fp16 : enable\n"
"#define M4(a,b) a=mad(b,a,b);b=mad(a,b,a);a=mad(b,a,b);b=mad(a,b,a);\n"
"#define M16(a,b) M4(a,b) M4(a,b) M4(a,b) M4(a,b)\n"
"#define M64(a,b) M16(a,b) M16(a,b) M16(a,b) M16(a,b)\n"
"#define K(n,T,S,C) kernel void n(global S *o, float s){T a=(T)((S)s)+(T)((S)get_local_id(0)*(S)0.001f),b=a*(S)0.5f;"
"for(int i=0;i<16;i++){M64(a,b)} T c=a+b; o[get_global_id(0)]=c.x+c.y+c.z+c.w;}\n"
"K(f32,float4,float,0)\nK(f16,half4,half,0)\n"
"kernel void copy(global const uint4 *a, global uint4 *b){size_t i=get_global_id(0);b[i]=a[i];}\n"
"kernel void nop(global uint *b){b[0]=1;}\n";

#define OK(x) do { cl_int e_ = (x); if (e_) { printf("%s: error %d\n", #x, e_); exit(1); } } while (0)

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

int main(void)
{
	enum { ITEMS = 1 << 18, BYTES = 32 << 20 };
	cl_platform_id p;
	cl_device_id d;
	cl_int e;
	char name[128];

	OK(clGetPlatformIDs(1, &p, NULL));
	OK(clGetDeviceIDs(p, CL_DEVICE_TYPE_GPU, 1, &d, NULL));
	OK(clGetDeviceInfo(d, CL_DEVICE_NAME, sizeof(name), name, NULL));
	cl_context c = clCreateContext(NULL, 1, &d, NULL, NULL, &e); OK(e);
	cl_command_queue q = clCreateCommandQueue(c, d, 0, &e); OK(e);
	cl_program pr = clCreateProgramWithSource(c, 1, &src, NULL, &e); OK(e);
	OK(clBuildProgram(pr, 1, &d, "-cl-fast-relaxed-math", NULL, NULL));
	cl_mem a = clCreateBuffer(c, CL_MEM_READ_WRITE, BYTES, NULL, &e); OK(e);
	cl_mem b = clCreateBuffer(c, CL_MEM_READ_WRITE, BYTES, NULL, &e); OK(e);
	printf("%s\n", name);
	const struct { const char *k; size_t items; int runs; double work; const char *unit; } t[] = {
		{ "f32", ITEMS, 20, ITEMS * 1024. * 4 * 2 / 1e9, "GFLOPS" },
		{ "f16", ITEMS, 20, ITEMS * 1024. * 4 * 2 / 1e9, "GFLOPS" },
		{ "copy", BYTES / 16, 40, 2. * BYTES / 1e9, "GB/s read+write" },
		{ "nop", 1, 200, 0, "" } };
	for (int i = 0; i < 4; i++) {
		cl_kernel k = clCreateKernel(pr, t[i].k, &e); OK(e);
		float s = 0.3f;

		OK(clSetKernelArg(k, 0, sizeof(a), &a));
		if (i < 2)
			OK(clSetKernelArg(k, 1, sizeof(s), &s));
		else if (i == 2)
			OK(clSetKernelArg(k, 1, sizeof(b), &b));
		double t0 = 0;
		for (int r = -3; r < t[i].runs; r++) {	/* three runs to raise the clock */
			if (!r)
				t0 = now();
			OK(clEnqueueNDRangeKernel(q, k, 1, NULL, &t[i].items, NULL, 0, NULL, NULL));
			OK(clFinish(q));
		}
		double ms = (now() - t0) / t[i].runs * 1e3;
		printf("%-5s %8.3f ms per job", t[i].k, ms);
		t[i].work ? printf(", %.1f %s\n", t[i].work / ms * 1e3, t[i].unit) : printf("\n");
	}
	return 0;
}
