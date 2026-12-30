# MMIO write diff around 4K REC entry (baseline stock)

- stock: window lines (5088307, 5272020), PAs written in window 2928, before 3919
- C: window lines (6159889, 6488992), PAs written in window 2928, before 3919
- dev: window lines (5856052, 6089716), PAs written in window 2928, before 3919

## C vs stock

92 PAs differ.

| PA | dev | pre stock | pre C | window stock | window C | PCs |
| --- | --- | --- | --- | --- | --- | --- |
| f2405404 | cxd-sio | 10000000 | 0 | 0,10000000 | 10000000,0 | 0x63a849a0,0x63a84db6 |
| f240540c | cxd-sio | 3000000 | 2000000 | 2000000,3000000 | 3000000,2000000 | 0x63a849ac,0x63a84dca |
| f2405410 | cxd-sio | 0 | 1000000 | 1000000,0 | 0,1000000 | 0x63a84970 |
| f2405754 | cxd-sio | 0 | 0 | 0,40113a4,40113a5,40113a6,40113a7,40113a8,40113a9,40113aa... | 0,401138b,401138c,401138d,401138e,401138f,4011390,4011391... | 0x63a84b2c |
| f2405758 | cxd-sio | 0 | 0 | 0,d2909,e2909,f2909,102909,112909,122909 | 0,2f2909,302909,312909,322909,332909,342909,352909... | 0x63a84b2c |
| f240577c | cxd-sio | 21ac0000 | 21ac0000 | 1570000,9a450000,21ac0000,5c960000,7c20000,c1110000,e7340000,21e70000... | 1570000,df3e0000,21ac0000,af450000,69960000,32c20000,f4110000,7e880000... | 0x63a84b2c |
| fc088370 | p2s | 0 | 0 | a,80,0,16 | a,80,0,18 | 0x637b0426 |
| fc088380 | p2s | 4 | 4 | 4,3c,1,7c,3e,2,6 | 4,3c,1,3e,7c,2 | 0x637b0426 |
| fc088390 | p2s | 4 | 4 | 0,3a,4,1 | 0,3a,4 | 0x637b0426 |
| fc088398 | p2s | 4 | 4 | 4,d,7c,b6,6,2 | 4,d,b6,6,2 | 0x637b0426 |
| fc08839c | p2s | 53 | 53 | 0,81,53,4,6 | 0,81,53,6 | 0x637b0426 |
| fc0885f8 | p2s | 0 | 0 | 6d,0,30,1 | 6d,0,1 | 0x637b0426 |
| fc099120 | anonc4bee800 | 3000029 | 3000029 | 3000021 | 2800021 | 0x637ae312 |
| fc09912c | anonc4bee800 | 2f70029 | 2f70029 | 2f70021 | 2770021 | 0x637ae312 |
| fc099134 | anonc4bee800 | 2f70029 | 2f70029 | 2f70021 | 2770021 | 0x637ae312 |
| fc09913c | anonc4bee800 | 2f80029 | 2f80029 | 2f80021 | 2780021 | 0x637ae312 |
| fc0a1244 | anonc4bf0000 | 17d037e | 17d037e | 2fa0dbf | 27a0dbf | 0x637ae312 |
| fc0a125c | anonc4bf0000 | 17d037c | 17d037c | 17d0dbd | 13c0dbd | 0x637ae312 |
| fc0a12b0 | anonc4bf0000 | 570052 | 570052 | 6d004a | 5b004a | 0x637ae312 |
| fc0a1344 | anonc4bf0000 | 3090370 | 3090370 | 2fb0db1 | 27a0db1 | 0x637ae312 |
| fc0a1354 | anonc4bf0000 | 2090370 | 2090370 | 2090370,2fb0db1,3ffe3ffe | 2090370,27a0db1,3ffe3ffe | 0x637ae312 |
| fc0a135c | anonc4bf0000 | 2f7002e | 2f7002e | 2f7002e,2f70025 | 2f7002e,277001d,2f70025 | 0x637ae312 |
| fc0a1378 | anonc4bf0000 | 2004c | 2004c | 70062 | 40062 | 0x637ae312 |
| fc0a137c | anonc4bf0000 | 1f9036d | 1f9036d | 2fb0da1 | 27a0da1 | 0x637ae312 |
| fc0a1434 | anonc4bf0a00 |  |  | 2fb0d71 | 27a0d71 | 0x637ae312 |
| fc0a1438 | anonc4bf0a00 |  |  | 70000 | 40000 | 0x637ae312 |
| fc0a143c | anonc4bf0a00 |  |  | 2c60d6c | 2630d6c | 0x637ae312 |
| fc0a144c | anonc4bf0a00 |  |  | 2fd3ffc | 27c3ffc | 0x637ae312 |
| fc0a1450 | anonc4bf0a00 |  |  | 70022 | 40022 | 0x637ae312 |
| fc0a1454 | anonc4bf0a00 |  |  | 2fb0d61 | 27a0d61 | 0x637ae312 |
| fc0a1c20 | cxd90045.imager | 2e0004 | 2e0004 | 250004 | 1d0004 | 0x637ae312 |
| fc0a1c2c | cxd90045.imager | 2f70000 | 2f70000 | 2f70000 | 2770000 | 0x637ae312 |
| fc0a1c44 | cxd90045.imager | 2e0004 | 2e0004 | 250004 | 1d0004 | 0x637ae312 |
| fc0a1c48 | cxd90045.imager | 2f70000 | 2f70000 | 2f70000 | 2770000 | 0x637ae312 |
| fc0a1d48 | cxd90045.imager |  |  | 2fb0007 | 27a0004 | 0x637ae312 |
| fc0a1d78 | cxd90045.imager |  |  | 2fb0007 | 27a0004 | 0x637ae312 |
| fc0a1e84 | cxd90045.imager |  |  | 70000 | 40000 | 0x637ae312 |
| fc0a1e88 | cxd90045.imager |  |  | 2fb0d3f | 27a0d3f | 0x637ae312 |
| fc0a1ec8 | cxd90045.imager |  |  | 70000 | 40000 | 0x637ae312 |
| fc0a1ecc | cxd90045.imager |  |  | 2fb0d3f | 27a0d3f | 0x637ae312 |
| fc0a2244 | cxd90045.imager |  |  | 2fa0dbf | 27a0dbf | 0x637ae312 |
| fc0a2258 | cxd90045.imager |  |  | 162000c | 131000c | 0x637ae312 |
| fc0a225c | cxd90045.imager |  |  | 2f90dbd | 2770dbd | 0x637ae312 |
| fc0a2290 | cxd90045.imager |  |  | 3ffe0cb4 | 3ffe0a40 | 0x637ae312 |
| fc0a2294 | cxd90045.imager |  |  | cac0000 | a280000 | 0x637ae312 |
| fc0a22a0 | cxd90045.imager |  |  | 3ffe0cac | 3ffe0a28 | 0x637ae312 |
| fc0a22b0 | cxd90045.imager |  |  | 6d0000 | 5b0000 | 0x637ae312 |
| fc0a2344 | cxd90045.imager |  |  | 3320db1 | 2910db1 | 0x637ae312 |
| fc0a2354 | cxd90045.imager |  |  | 3320db1,3ffe3ffe | 2910db1,3ffe3ffe | 0x637ae312 |
| fc0a237c | cxd90045.imager |  |  | 32a0da1 | 2890da1 | 0x637ae312 |
| fc0a239c | cxd90045.imager |  |  | 332032f | 291028d | 0x637ae312 |
| fc0a2434 | cxd90045.imager |  |  | 3320d71 | 2910d71 | 0x637ae312 |
| fc0a2438 | cxd90045.imager |  |  | 30000 | 20000 | 0x637ae312 |
| fc0a243c | cxd90045.imager |  |  | 3320d6c | 2910d6c | 0x637ae312 |
| fc0a244c | cxd90045.imager |  |  | 3343ffc | 2933ffc | 0x637ae312 |
| fc0a2454 | cxd90045.imager |  |  | 32a0d61 | 2890d61 | 0x637ae312 |
| fc0a2c00 | cxd90045.imager |  |  | 3c | 1e | 0x637ae312 |
| fc0a2c20 | cxd90045.imager |  |  | 3fc20000 | 3fcc0000 | 0x637ae312 |
| fc0a2c44 | cxd90045.imager |  |  | 3fc20000 | 3fcc0000 | 0x637ae312 |
| fc0a2d48 | cxd90045.imager |  |  | 32a0000 | 2890000 | 0x637ae312 |
| fc0a2d78 | cxd90045.imager |  |  | 32a0000 | 2890000 | 0x637ae312 |
| fc0a2e88 | cxd90045.imager |  |  | 32a0d3f | 2890d3f | 0x637ae312 |
| fc0a2ecc | cxd90045.imager |  |  | 32a0d3f | 2890d3f | 0x637ae312 |
| fc0a2f08 | cxd90045.imager |  |  | 1440000,14402bd | 1440000,144025e | 0x637ad8b0,0x637ad8c0 |
| fc0a3508 | cxd90045.imager | 0 | 0 | 0,fffffffc | 0 | 0x637ad6f2 |
| fc0a350c | cxd90045.imager | 0 | 0 | 0,fffffffc | 0 | 0x637ad6fe |
| fc0a3510 | cxd90045.imager | 0 | 0 | 0,fffffffc | 0 | 0x637ad70a |
| fc0a3514 | cxd90045.imager | 0 | 0 | 0,fffffffc | 0 | 0x637ad716 |
| fc0a5508 | cxd90045.imager |  |  | bc4 | 9d0 | 0x637adede |
| fc0a5510 | cxd90045.imager |  |  | bc4 | 9d0 | 0x637adef6 |
| fc0a5518 | cxd90045.imager |  |  | bc4 | 9d0 | 0x637adf0e |
| fc0a5520 | cxd90045.imager |  |  | bc4 | 9d0 | 0x63cebc8c |
| fc0a5f00 | cxd90045.imager |  |  | 58585802,58585800 | 58585802 | 0x63cebf04 |
| fc0a6508 | cxd90045.imager |  |  | d0 | 58 | 0x637adede |
| fc0a6510 | cxd90045.imager |  |  | d0 | 58 | 0x637adef6 |
| fc0a6518 | cxd90045.imager |  |  | d0 | 58 | 0x637adf0e |
| fc0a6520 | cxd90045.imager |  |  | d0 | 58 | 0x63cebc8c |
| fc0a6f00 | cxd90045.imager |  |  | 58585802,58585800 | 58585802 | 0x63cebf04 |
| fc0a7018 | cxd90045.imager | 66940 | 66940 | 27baf0 | 2109f0 | 0x637ae312 |
| fc0a701c | cxd90045.imager | 208 | 208 | 2f8 | 278 | 0x637ae312 |
| fc0a7068 | cxd90045.imager | 820 | 820 | 17c0 | 13c0 | 0x637ae312 |
| fc0a8714 | cxd90045.imager |  |  | 49d77 | 3fc5b | 0x637aa93e |
| fc0a8a14 | cxd90045.imager |  |  | 5596d | 44ce9 | 0x637aa986 |
| fc0a9224 | cxd90045.imager |  |  | b00 | 980 | 0x63ce88f8 |
| fc0a9228 | cxd90045.imager |  |  | cc0 | a40 | 0x63ce8906 |
| fc0a92a0 | cxd90045.imager |  |  | b00 | 980 | 0x63ce88ea |
| fc0a92a4 | cxd90045.imager |  |  | cc0 | a40 | 0x63ce88f8 |
| fc0a92a8 | cxd90045.imager |  |  | b00 | 980 | 0x63ce8906 |
| fc0ac324 | cxd90045.imager |  |  | 17c0 | 13c0 | 0x63ce88f8 |
| fc0ad314 | cxd90045.ofmt0 | cdea | cdea | 4fb72 | 424a2 | 0x637ae312 |
| fc0ad620 | cxd90045.ofmt0 | 208032a | 208032a | 2f80d6c | 2780d6c | 0x637ae312 |
| fc0ad62c | cxd90045.ofmt0 | 207032a | 207032a | 2f70d6c | 2770d6c | 0x637ae312 |

## dev vs stock

20 PAs differ.

| PA | dev | pre stock | pre dev | window stock | window dev | PCs |
| --- | --- | --- | --- | --- | --- | --- |
| f2405754 | cxd-sio | 0 | 0 | 0,40113a4,40113a5,40113a6,40113a7,40113a8,40113a9,40113aa... | 4011314,0,4011315,4011316,4011317,4011318,4011319,401131a... | 0x63a84b2c |
| f2405758 | cxd-sio | 0 | 0 | 0,d2909,e2909,f2909,102909,112909,122909 | 262909,0,272909,282909,292909,2a2909,2b2909,2c2909... | 0x63a84b2c |
| f240577c | cxd-sio | 21ac0000 | 21ac0000 | 1570000,9a450000,21ac0000,5c960000,7c20000,c1110000,e7340000,21e70000... | 138a0000,21ac0000,1570000,fc180000,a74c0000,619f0000,47ba0000,81690000... | 0x63a84b2c |
| fc088380 | p2s | 4 | 4 | 4,3c,1,7c,3e,2,6 | 4,3c,1,7c,2 | 0x637b0426 |
| fc088384 | p2s | 1b | 1b | 0,28,1b,4,2 | 0,28,1b,4 | 0x637b0426 |
| fc088390 | p2s | 4 | 4 | 0,3a,4,1 | 0,3a,4 | 0x637b0426 |
| fc088398 | p2s | 4 | 4 | 4,d,7c,b6,6,2 | 4,d,7c,6,2 | 0x637b0426 |
| fc08839c | p2s | 53 | 53 | 0,81,53,4,6 | 0,81,53,4 | 0x637b0426 |
| fc0883a0 | p2s | 0 | 0 | 3,4,0,1,ff | 3,4,0,1 | 0x637b0426 |
| fc0883a4 | p2s | 81 | 81 | 0,db,81,f | 0,db,81 | 0x637b0426 |
| fc0883a8 | p2s | 4 | 4 | 0,30,4,ff,1 | 0,30,4 | 0x637b0426 |
| fc0883ac | p2s | 81 | 81 | 0,44,81,f | 0,44,81 | 0x637b0426 |
| fc0a3d00 | cxd90045.imager | 2000000 | 2000000 | 2000000,39e0000 | 2000000 | 0x63ceb50a |
| fc0a4d00 | cxd90045.imager |  |  | 39e0000,2000000 | 2000000 | 0x63ceb50a |
| fc0a5100 | cxd90045.imager | 1010000 | 1010000 | 1010000,101039e,1010200 | 1010000,1010200 | 0x63ceb5e4,0x63ceb5f6,0x63ceb608 |
| fc0a5d00 | cxd90045.imager |  |  | 39e0000,2000000 | 2000000 | 0x63cebbfa |
| fc0a5f00 | cxd90045.imager |  |  | 58585802,58585800 | 58585802 | 0x63cebf04 |
| fc0a6100 | cxd90045.imager | 1010000 | 1010000 | 1010000,101039e,1010200 | 1010000,1010200 | 0x63ceb5e4,0x63ceb5f6,0x63ceb608 |
| fc0a6d00 | cxd90045.imager |  |  | 39e0000,2000000 | 2000000 | 0x63cebbfa |
| fc0a6f00 | cxd90045.imager |  |  | 58585802,58585800 | 58585802 | 0x63cebf04 |
