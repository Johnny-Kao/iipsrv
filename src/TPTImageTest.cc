/* Regression test for the active directory in a tiled TIFF pyramid. */
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <unistd.h>

#include "TPTImage.h"
#include "Logger.h"

// Required by TPTImage and IIPImage, which share the server's mutable logger.
Logger logfile;

class TestFailure : public std::runtime_error {
public:
  using std::runtime_error::runtime_error;
};

static void require( bool condition, const char* message ){
  if( !condition ) throw TestFailure( message );
}

static void writePyramid( const std::string& path, bool subifd ){
  std::unique_ptr<TIFF, decltype(&TIFFClose)> tiff( TIFFOpen(path.c_str(), "w"), &TIFFClose );
  require( tiff.get() != nullptr, "Cannot create test TIFF" );

  for( unsigned int level=0; level<2; ++level ){
    const unsigned int size = 256 >> level;
    const unsigned int tile = 64;
    const unsigned char value = level ? 173 : 41;
    toff_t offset = 0;
    require( TIFFSetField(tiff.get(), TIFFTAG_IMAGEWIDTH, size) &&
             TIFFSetField(tiff.get(), TIFFTAG_IMAGELENGTH, size) &&
             TIFFSetField(tiff.get(), TIFFTAG_TILEWIDTH, tile) &&
             TIFFSetField(tiff.get(), TIFFTAG_TILELENGTH, tile) &&
             TIFFSetField(tiff.get(), TIFFTAG_SAMPLESPERPIXEL, 3) &&
             TIFFSetField(tiff.get(), TIFFTAG_BITSPERSAMPLE, 8) &&
             TIFFSetField(tiff.get(), TIFFTAG_PHOTOMETRIC, PHOTOMETRIC_RGB) &&
             TIFFSetField(tiff.get(), TIFFTAG_PLANARCONFIG, PLANARCONFIG_CONTIG) &&
             TIFFSetField(tiff.get(), TIFFTAG_COMPRESSION, COMPRESSION_NONE) &&
             TIFFSetField(tiff.get(), TIFFTAG_SUBFILETYPE, level ? FILETYPE_REDUCEDIMAGE : 0) &&
             TIFFSetField(tiff.get(), TIFFTAG_XRESOLUTION, 72.0) &&
             TIFFSetField(tiff.get(), TIFFTAG_YRESOLUTION, 72.0) &&
             TIFFSetField(tiff.get(), TIFFTAG_RESOLUTIONUNIT, RESUNIT_INCH),
             "Cannot set test TIFF fields" );

    if( subifd && level == 0 )
      require( TIFFSetField(tiff.get(), TIFFTAG_SUBIFD, 1, &offset), "Cannot set SubIFD" );

    std::array<unsigned char, tile * tile * 3> pixels;
    pixels.fill( value );
    for( unsigned int y=0; y<size; y+=tile )
      for( unsigned int x=0; x<size; x+=tile )
        require( TIFFWriteEncodedTile(tiff.get(), TIFFComputeTile(tiff.get(),x,y,0,0),
                                      pixels.data(),pixels.size()) >= 0, "Cannot write tile" );
    require( TIFFWriteDirectory(tiff.get()), "Cannot write directory" );
  }
}

static void checkPyramid( const std::string& path, bool subifd ){
  writePyramid( path, subifd );
  TPTImage image( path );
  image.Initialise();
  image.openImage();
  require( image.getNumResolutions() == 2, "Expected two pyramid levels" );

  // Read a reduced-resolution tile, then return to the full-resolution IFD.
  // A directory number alone does not identify the current SubIFD.
  for( unsigned int resolution : {0u, 1u, 0u, 0u, 1u} ){
    RawTile tile = image.getTile( 0, 90, resolution, -1, 0 );
    const unsigned char expected = resolution ? 41 : 173;
    require( tile.width == 64 && tile.height == 64 && tile.channels == 3 &&
             tile.bpc == 8 && tile.dataLength == 64*64*3 && tile.data != nullptr,
             "Unexpected tile metadata" );
    const auto* data = static_cast<const unsigned char*>(tile.data);
    require( std::all_of(data, data + tile.dataLength,
                         [expected](unsigned char sample){ return sample == expected; }),
             "Tile returned from the wrong resolution" );
  }
}

int main(){
  std::string directory = "subifd-regression-XXXXXX";
  if( !mkdtemp(&directory[0]) ){
    std::cerr << "Cannot create test directory" << std::endl;
    return 1;
  }

  const std::string path = directory + "/pyramid.tif";
  int result = 0;
  try {
    checkPyramid(path, false);
    checkPyramid(path, true);
  }
  catch( const std::exception& error ){
    std::cerr << error.what() << std::endl;
    result = 1;
  }
  std::remove(path.c_str());
  rmdir(directory.c_str());
  return result;
}
