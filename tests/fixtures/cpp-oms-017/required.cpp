// Expected compile failure. Indirection could make this declaration fit in
// memory, but no finite value can satisfy the mandatory Next occurrence.
struct Required {
    Required next;
};