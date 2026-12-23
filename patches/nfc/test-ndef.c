#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
#include "ndef_tag.h"
int main(void){
 u8 f[1024]={0,3,1,2,3}, reply[242], sel=0;
 u8 app[]={0,0xa4,4,0,7,0xd2,0x76,0,0,0x85,1,1,0};
 u8 file[]={0,0xa4,0,12,2,0xe1,3};
 u8 read[]={0,0xb0,0,0,15};
 #define exchange(c) ndef_apdu(&sel,f,sizeof f,c,sizeof c,reply)
 assert(exchange(read)==2 && reply[0]==0x69);
 assert(exchange(app)==2 && reply[0]==0x90);
 assert(exchange(file)==2 && reply[0]==0x90);
 assert(exchange(read)==17 && reply[14]==255 && reply[15]==0x90);
 file[6]=4;
 assert(exchange(file)==2 && sel==4);
 assert(exchange(read)==17 && !memcmp(reply,f,5));
 read[1]=0xd6;
 assert(exchange(read)==2 && reply[0]==0x6d);
 read[1]=0xb0;
 for(int i=0;i<65536;i++){
  read[2]=i>>8; read[3]=i; read[4]=i;
  assert(exchange(read)<=242);
 }
 return 0;
}
